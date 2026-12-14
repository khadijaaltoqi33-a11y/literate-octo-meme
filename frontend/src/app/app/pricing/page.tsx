"use client";
import * as React from "react";
import { useSearchParams } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { Calculator, Check, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/ui/field";
import { Alert } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/misc";
import { Money } from "@/components/ui/money";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { Select, useErrorText } from "@/components/finance/ui";
import { api } from "@/lib/api";
import { GateNotice, isGate } from "@/components/p5/upgrade";
import { baisaToOmr, omrToBaisa, useBiz, useProducts, type Product } from "@/lib/finance";
import { cn } from "@/lib/utils";
import { useF } from "@/messages/finance";

type Outcome = {
  price_baisa: number; revenue_baisa: number; profit_per_unit_baisa: number; total_profit_baisa: number;
  margin_pct: string | null; markup_pct: string | null; break_even_qty: number | null; break_even_reason: string | null;
};
type PricingOut = {
  total_cost_baisa: number; variable_cost_baisa: number; fixed_cost_baisa: number; cost_per_unit_baisa: number;
  variable_cost_per_unit_baisa: number; break_even_price_baisa: number; quantity: string; margin_pct: string;
  suggested: Outcome; simulated: Outcome | null; scenarios: (Outcome & { margin_pct: string })[];
};

const COSTS = ["raw_materials", "packaging", "labor", "delivery", "operating", "overhead"] as const;
type CostKey = (typeof COSTS)[number];
type Inputs = Record<CostKey, string> & { quantity: string; margin_pct: string; rounding_step: string };
const EMPTY: Inputs = { raw_materials: "", packaging: "", labor: "", delivery: "", operating: "", overhead: "", quantity: "1", margin_pct: "30", rounding_step: "0" };
const EXAMPLE: Inputs = { ...EMPTY, raw_materials: "12", packaging: "4", labor: "6", overhead: "2", quantity: "20", margin_pct: "30" };
const MONEY_RE = /^\d+(\.\d{1,3})?$/;
const QTY_RE = /^\d+(\.\d{1,3})?$/;
const MARGIN_RE = /^\d{1,2}(\.\d)?$/;

export default function PricingPage() {
  return <React.Suspense><Pricing /></React.Suspense>;
}

function Pricing() {
  const { f, fmt } = useF();
  const sp = useSearchParams();
  const errText = useErrorText();
  const [v, setV] = React.useState<Inputs>(EMPTY);
  const [sim, setSim] = React.useState<number | null>(null); // baisa, null = follow suggested price
  const [out, setRes] = React.useState<PricingOut | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(false);
  const [gate, setGate] = React.useState<unknown>(null);
  const { base } = useBiz();

  const labels: Record<CostKey, string> = {
    raw_materials: f.pricing.raw, packaging: f.pricing.packaging, labor: f.pricing.labor,
    delivery: f.pricing.delivery, operating: f.pricing.operating, overhead: f.pricing.overhead,
  };
  const invalid: Partial<Record<keyof Inputs, boolean>> = {};
  for (const k of COSTS) if (v[k] && !MONEY_RE.test(v[k].trim())) invalid[k] = true;
  if (!QTY_RE.test(v.quantity.trim()) || Number(v.quantity) <= 0) invalid.quantity = true;
  if (!MARGIN_RE.test(v.margin_pct.trim()) || Number(v.margin_pct) >= 95) invalid.margin_pct = true;
  const anyInvalid = Object.keys(invalid).length > 0;
  const hasCost = COSTS.some((k) => Number(v[k] || 0) > 0);
  const res = anyInvalid || !hasCost ? null : out;

  // Server-side deterministic calculation (debounced). The browser does no financial math beyond input parsing.
  const reqId = React.useRef(0);
  React.useEffect(() => {
    if (anyInvalid || !hasCost) return;
    const id = ++reqId.current;
    const t = setTimeout(async () => {
      setLoading(true); setError(null);
      try {
        const body = Object.fromEntries(COSTS.map((k) => [k, v[k].trim() || "0"])) as Record<string, string>;
        const out = await api<PricingOut>(`${base}/pricing/calculate`, {
          method: "POST",
          body: { ...body, quantity: v.quantity.trim(), margin_pct: v.margin_pct.trim(), rounding_step: v.rounding_step,
            price: sim !== null ? baisaToOmr(sim) : null },
        });
        if (id === reqId.current) setRes(out);
      } catch (e) { if (id === reqId.current) { if (isGate(e)) setGate(e); else setError(errText(e)); } }
      finally { if (id === reqId.current) setLoading(false); }
    }, 250);
    return () => clearTimeout(t);
  }, [v, sim, anyInvalid, hasCost, errText, base]);

  // ?product=<id> : start the simulation from that product's current price and preselect it for "apply".
  const products = useProducts();
  const productParam = sp.get("product");
  const [applyTo, setApplyTo] = React.useState<string>("");
  const [prefilled, setPrefilled] = React.useState(false);
  if (!prefilled && productParam && products.data) {
    setPrefilled(true);
    const p = products.data.find((x) => x.id === productParam);
    if (p) {
      setApplyTo(p.id);
      if (p.unit_cost_baisa > 0 && !hasCost) setV({ ...v, raw_materials: baisaToOmr(p.unit_cost_baisa), quantity: "1" });
      if (p.price_baisa > 0) setSim(p.price_baisa);
    }
  }

  const set = (k: keyof Inputs) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setV({ ...v, [k]: e.target.value });
  const shown = res?.simulated ?? res?.suggested;

  const sliderMin = res ? Math.max(1, Math.floor(res.variable_cost_per_unit_baisa / 2 / 50) * 50) : 0;
  const sliderMax = res ? Math.max(sliderMin + 1000, Math.ceil((res.suggested.price_baisa * 2) / 50) * 50) : 1000;
  const simValue = sim ?? res?.suggested.price_baisa ?? 0;

  function beqText(o: Outcome) {
    if (o.break_even_reason === "no_fixed_costs") return f.pricing.beqNoFixed;
    if (o.break_even_reason === "price_below_variable_cost") return f.pricing.beqBelow;
    return fmt(f.pricing.beqUnits, { n: o.break_even_qty ?? "—" });
  }

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-brand">{f.pricing.title}</h1>
          <p className="text-sm text-muted">{f.pricing.sub}</p>
        </div>
        <Button variant="soft" onClick={() => { setV(EXAMPLE); setSim(null); }} data-testid="pricing-example"><Sparkles />{f.pricing.example}</Button>
      </header>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <Card>
          <CardHeader><CardTitle>{f.pricing.costs}</CardTitle><CardDescription>{f.pricing.assumptions}</CardDescription></CardHeader>
          <CardContent className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              {COSTS.map((k) => (
                <Field key={k} id={`pc-${k}`} label={labels[k]} error={invalid[k] ? f.common.invalidAmount : undefined}>
                  <Input id={`pc-${k}`} inputMode="decimal" dir="ltr" placeholder="0.000" value={v[k]} onChange={set(k)} data-testid={`pc-${k}`} />
                </Field>
              ))}
            </div>
            <div className="grid grid-cols-2 gap-3">
              <Field id="pc-quantity" label={f.pricing.quantity} error={invalid.quantity ? f.common.invalidQty : undefined}>
                <Input id="pc-quantity" inputMode="decimal" dir="ltr" value={v.quantity} onChange={set("quantity")} data-testid="pc-quantity" />
              </Field>
              <Field id="pc-margin" label={`${f.pricing.margin} %`} error={invalid.margin_pct ? "0 – 94.9" : undefined}>
                <Input id="pc-margin" inputMode="decimal" dir="ltr" value={v.margin_pct} onChange={(e) => { setSim(null); set("margin_pct")(e); }} data-testid="pc-margin" />
              </Field>
            </div>
            <Field id="pc-round" label={f.pricing.rounding}>
              <Select id="pc-round" value={v.rounding_step} onChange={(e) => { setSim(null); set("rounding_step")(e); }}>
                <option value="0">{f.pricing.roundNone}</option>
                {["0.050", "0.100", "0.250", "0.500", "1.000"].map((s) => <option key={s} value={s}>{s}</option>)}
              </Select>
            </Field>
          </CardContent>
        </Card>

        <div className="space-y-4">
          {gate ? <GateNotice error={gate} /> : null}
          {error && <Alert variant="danger">{error}</Alert>}
          {!res ? (
            <Card><CardContent className="flex flex-col items-center gap-2 py-14 text-center text-muted">
              {loading ? <Skeleton className="h-24 w-full" /> : <><Calculator className="size-8" />{f.pricing.sub}</>}
            </CardContent></Card>
          ) : (
            <>
              <Card className={cn(loading && "opacity-70 transition-opacity")} data-testid="pricing-results">
                <CardHeader><CardTitle>{f.pricing.results}</CardTitle></CardHeader>
                <CardContent className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                  <Stat label={f.pricing.totalCost} baisa={res.total_cost_baisa} testId="pr-total-cost" />
                  <Stat label={f.pricing.unitCost} baisa={res.cost_per_unit_baisa} testId="pr-unit-cost" />
                  <Stat label={f.pricing.breakEven} baisa={res.break_even_price_baisa} testId="pr-break-even" />
                  <Stat label={f.pricing.suggested} baisa={res.suggested.price_baisa} testId="pr-suggested" strong />
                  <Stat label={f.pricing.profitUnit} baisa={res.suggested.profit_per_unit_baisa} testId="pr-profit-unit" />
                  <Stat label={f.pricing.totalProfit} baisa={res.suggested.total_profit_baisa} testId="pr-total-profit" />
                  <Stat label={f.pricing.marginAct} text={res.suggested.margin_pct !== null ? `${res.suggested.margin_pct}%` : "—"} testId="pr-margin" />
                  <Stat label={f.pricing.markup} text={res.suggested.markup_pct !== null ? `${res.suggested.markup_pct}%` : "—"} />
                  <Stat label={f.pricing.beq} text={res.suggested.break_even_qty !== null ? String(res.suggested.break_even_qty) : "—"} testId="pr-beq" />
                  <p className="col-span-full text-xs text-muted">{beqText(res.suggested)}</p>
                </CardContent>
              </Card>

              <Card>
                <CardHeader><CardTitle>{f.pricing.simulate}</CardTitle></CardHeader>
                <CardContent className="space-y-3">
                  <div className="flex flex-wrap items-center gap-3">
                    <input type="range" aria-label={f.pricing.simPrice} className="min-w-48 flex-1 accent-[var(--color-primary)]"
                      min={sliderMin} max={sliderMax} step={50} value={Math.min(Math.max(simValue, sliderMin), sliderMax)}
                      onChange={(e) => setSim(Number(e.target.value))} data-testid="sim-slider" />
                    <Input aria-label={f.pricing.simPrice} className="w-28" dir="ltr" inputMode="decimal" key={simValue}
                      defaultValue={baisaToOmr(simValue)} data-testid="sim-price"
                      onBlur={(e) => { const b = omrToBaisa(e.target.value); if (b !== null && b > 0) setSim(b); }}
                      onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
                    {sim !== null && <Button variant="ghost" size="sm" onClick={() => setSim(null)}>{f.pricing.suggested}</Button>}
                  </div>
                  {shown && (
                    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4" data-testid="sim-results">
                      <Stat label={f.pricing.profitUnit} baisa={shown.profit_per_unit_baisa} />
                      <Stat label={f.pricing.totalProfit} baisa={shown.total_profit_baisa} />
                      <Stat label={f.pricing.marginAct} text={shown.margin_pct !== null ? `${shown.margin_pct}%` : "—"} />
                      <Stat label={f.pricing.beq} text={shown.break_even_qty !== null ? String(shown.break_even_qty) : "—"} />
                      <p className={cn("col-span-full text-xs", shown.profit_per_unit_baisa < 0 ? "text-danger" : "text-muted")}>
                        {shown.profit_per_unit_baisa < 0 && `${f.pricing.loss} · `}{beqText(shown)}
                      </p>
                    </div>
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader><CardTitle>{f.pricing.scenarios}</CardTitle></CardHeader>
                <CardContent>
                  <Table data-testid="scenarios">
                    <THead><TR><TH>{f.pricing.margin}</TH><TH>{f.pricing.suggested}</TH><TH>{f.pricing.profitUnit}</TH><TH>{f.pricing.totalProfit}</TH><TH>{f.pricing.beq}</TH></TR></THead>
                    <TBody>{res.scenarios.map((s) => (
                      <TR key={s.margin_pct}>
                        <TD className="tabular" dir="ltr">{Number(s.margin_pct)}%</TD>
                        <TD><Money baisa={s.price_baisa} className="font-medium" /></TD>
                        <TD><Money baisa={s.profit_per_unit_baisa} /></TD>
                        <TD><Money baisa={s.total_profit_baisa} /></TD>
                        <TD className="tabular">{s.break_even_qty ?? "—"}</TD>
                      </TR>
                    ))}</TBody>
                  </Table>
                </CardContent>
              </Card>

              <ApplyCard products={products.data} applyTo={applyTo} setApplyTo={setApplyTo}
                price={shown?.price_baisa ?? res.suggested.price_baisa} unitCost={res.cost_per_unit_baisa} />
            </>
          )}
        </div>
      </div>
    </div>
  );
}

function Stat({ label, baisa, text, testId, strong }: { label: string; baisa?: number; text?: string; testId?: string; strong?: boolean }) {
  return (
    <div data-testid={testId} className={cn("rounded-xl border border-border p-3", strong && "border-primary/40 bg-mint/50")}>
      <p className="text-xs text-muted">{label}</p>
      <p className={cn("mt-0.5 font-display text-lg font-semibold", baisa !== undefined && baisa < 0 && "text-danger")}>
        {baisa !== undefined ? <Money baisa={baisa} /> : <bdi dir="ltr" className="tabular">{text}</bdi>}
      </p>
    </div>
  );
}

function ApplyCard({ products, applyTo, setApplyTo, price, unitCost }: {
  products?: Product[]; applyTo: string; setApplyTo: (id: string) => void; price: number; unitCost: number;
}) {
  const { f } = useF();
  const { base } = useBiz();
  const qc = useQueryClient();
  const errText = useErrorText();
  const [busy, setBusy] = React.useState(false);
  const [msg, setMsg] = React.useState<{ ok: boolean; text: string } | null>(null);
  if (!products?.length) return null;
  async function apply() {
    const p = products!.find((x) => x.id === applyTo);
    if (!p) return;
    setBusy(true); setMsg(null);
    try {
      await api(`${base}/products/${p.id}`, { method: "PUT", body: {
        name: p.name, kind: p.kind, category: p.category, unit: p.unit, description: p.description, aliases: p.aliases,
        track_inventory: p.track_inventory, stock_qty: p.track_inventory ? p.stock_qty ?? "0" : null,
        price: baisaToOmr(price), unit_cost: baisaToOmr(unitCost),
      } });
      qc.invalidateQueries({ queryKey: ["products"] }); qc.invalidateQueries({ queryKey: ["product"] });
      setMsg({ ok: true, text: f.pricing.applied });
    } catch (e) { setMsg({ ok: false, text: errText(e) }); } finally { setBusy(false); }
  }
  return (
    <Card>
      <CardHeader>
        <CardTitle>{f.pricing.apply}</CardTitle>
        <CardDescription>{f.pricing.suggested}: <Money baisa={price} /> · {f.pricing.unitCost}: <Money baisa={unitCost} /></CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="flex flex-wrap gap-2">
          <Select aria-label={f.pricing.applyPick} value={applyTo} onChange={(e) => { setApplyTo(e.target.value); setMsg(null); }} className="min-w-52 flex-1" data-testid="apply-product">
            <option value="">{f.pricing.applyPick}</option>
            {products.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
          <Button onClick={apply} disabled={!applyTo || price <= 0} loading={busy} data-testid="apply-price"><Check />{f.common.confirm}</Button>
        </div>
        {msg && <Alert variant={msg.ok ? "success" : "danger"}>{msg.text}</Alert>}
      </CardContent>
    </Card>
  );
}
