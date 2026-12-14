"use client";
/* eslint-disable @typescript-eslint/no-explicit-any -- cards are server-shaped JSON rendered per kind */
import * as React from "react";
import Link from "next/link";
import { AlertTriangle, CheckCircle2, CircleSlash, Clock, Download, ExternalLink, Lightbulb, Pencil, ShieldAlert, Sparkles, TrendingDown, TrendingUp, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Money } from "@/components/ui/money";
import { Select, useErrorText } from "@/components/finance/ui";
import { api, apiDownload } from "@/lib/api";
import type { Card, TxnPreviewCard } from "@/lib/ai";
import { cn } from "@/lib/utils";
import { useA } from "@/messages/ai";
import { useF } from "@/messages/finance";
import { IntelCard } from "@/components/intel/cards";
import { safeLink } from "@/lib/intel";

type Num = number;
const n = (v: unknown) => Number(v ?? 0) as Num;

function Shell({ title, icon, children, testId, className }: {
  title: React.ReactNode; icon?: React.ReactNode; children: React.ReactNode; testId?: string; className?: string;
}) {
  return (
    <div data-testid={testId} className={cn("mt-2 rounded-2xl border border-border bg-card p-4 shadow-sm", className)}>
      <p className="mb-3 flex items-center gap-2 font-display text-sm font-semibold text-brand">{icon}{title}</p>
      {children}
    </div>
  );
}

function Row({ label, children, strong }: { label: string; children: React.ReactNode; strong?: boolean }) {
  return (
    <div className="flex items-center justify-between gap-3 border-b border-border/60 py-1.5 text-sm last:border-0">
      <span className="text-muted">{label}</span>
      <span className={cn("text-end", strong && "font-bold text-brand")}>{children}</span>
    </div>
  );
}

// ================================================================================================ preview
export function TxnPreview({ card, base, onChanged }: { card: TxnPreviewCard; base: string; onChanged: (saved?: { seq: number; id: string }) => void }) {
  const { a, locale } = useA();
  const { f } = useF();
  const errText = useErrorText();
  const [busy, setBusy] = React.useState<null | "confirm" | "cancel">(null);
  const [error, setError] = React.useState<string | null>(null);
  const [editing, setEditing] = React.useState(false);
  const p = card.preview;
  const status = card.status; // the server marks expired proposals when the conversation is loaded
  const items = ["sale", "purchase", "sale_return"].includes(p.type);

  async function act(kind: "confirm" | "cancel") {
    setBusy(kind);
    setError(null);
    try {
      const r = await api<{ seq?: number; transaction_id?: string }>(`${base}/ai/actions/${card.action_id}/${kind}`, { method: "POST", body: {} });
      onChanged(kind === "confirm" && r.seq ? { seq: r.seq, id: r.transaction_id! } : undefined);
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(null);
    }
  }

  const statusBadge = {
    pending: <Badge variant="warning"><Clock className="size-3.5" />{a.preview.pending}</Badge>,
    confirmed: <Badge variant="success"><CheckCircle2 className="size-3.5" />{a.preview.confirmed}</Badge>,
    cancelled: <Badge variant="neutral"><CircleSlash className="size-3.5" />{a.preview.cancelled}</Badge>,
    expired: <Badge variant="neutral"><Clock className="size-3.5" />{a.preview.expired}</Badge>,
  }[status];

  return (
    <Shell testId="txn-preview" className={cn(status === "pending" && "border-primary/50 ring-2 ring-primary/10")}
      title={<span className="flex w-full flex-wrap items-center justify-between gap-2"><span>{a.preview.title}</span>{statusBadge}</span>}>
      <div data-testid="preview-fields">
        <Row label={a.preview.type}><Badge variant="brand">{f.types[p.type] ?? p.type}</Badge></Row>
        {p.product_name && <Row label={a.preview.product}>
          <span data-testid="pv-product">{p.product_name}</span>
          <span className="ms-2 inline-block text-xs text-muted">{p.product_matched ? a.preview.matched : items ? a.preview.notMatched : ""}</span>
        </Row>}
        {items && p.quantity && <Row label={a.preview.qty}><span data-testid="pv-qty" className="tabular">{p.quantity}</span></Row>}
        {items && p.unit_price_baisa !== undefined && <Row label={a.preview.unit}><Money baisa={p.unit_price_baisa} /></Row>}
        {p.category_name_ar && <Row label={a.preview.category}>{locale === "ar" ? p.category_name_ar : p.category_name_en}</Row>}
        <Row label={a.preview.total} strong><span data-testid="pv-total"><Money baisa={p.total_baisa} /></span></Row>
        <Row label={a.preview.paid}><span data-testid="pv-paid"><Money baisa={p.paid_baisa} /></span></Row>
        {p.outstanding_baisa > 0 && <Row label={a.preview.outstanding}><span data-testid="pv-outstanding" className="font-semibold text-warning"><Money baisa={p.outstanding_baisa} /></span></Row>}
        <Row label={a.preview.method}>{f.methods[p.payment_method] ?? p.payment_method}</Row>
        {p.party_name && <Row label={a.preview.party}>
          <span data-testid="pv-party">{p.party_name}</span>{p.party_new && <span className="ms-2 inline-block text-xs text-muted">({a.preview.newParty})</span>}
        </Row>}
        <Row label={a.preview.date}><bdi className="tabular">{p.txn_date}</bdi></Row>
      </div>
      {(p.assumptions?.length > 0) && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {p.assumptions.map((x) => <Badge key={x} variant="outline">{a.assumptions[x] ?? x}</Badge>)}
        </div>
      )}
      {card.warnings?.length > 0 && (
        <ul className="mt-3 space-y-1.5">
          {card.warnings.map((w) => (
            <li key={w} className="flex items-start gap-2 rounded-lg bg-warning-bg px-3 py-2 text-xs text-warning">
              <AlertTriangle className="mt-0.5 size-3.5 shrink-0" />{a.warnings[w] ?? w}
            </li>
          ))}
        </ul>
      )}
      <p className="mt-3 text-xs text-muted">{a.preview.engine[card.engine] ?? ""}</p>
      {error && <p role="alert" className="mt-2 text-sm text-danger">{error}</p>}
      {status === "pending" && (
        <div className="mt-3 flex flex-wrap gap-2">
          <Button size="sm" onClick={() => act("confirm")} loading={busy === "confirm"} disabled={!!busy} data-testid="pv-confirm">
            <CheckCircle2 />{a.preview.confirm}
          </Button>
          <Button size="sm" variant="secondary" onClick={() => setEditing(true)} disabled={!!busy} data-testid="pv-edit"><Pencil />{a.preview.edit}</Button>
          <Button size="sm" variant="ghost" onClick={() => act("cancel")} loading={busy === "cancel"} disabled={!!busy} data-testid="pv-cancel"><X />{a.preview.cancel}</Button>
          <span className="self-center text-xs text-muted">{a.preview.nothingSaved}</span>
        </div>
      )}
      {status === "confirmed" && card.transaction_id && (
        <Button asChild size="sm" variant="soft" className="mt-3"><Link href={`/app/transactions/${card.transaction_id}`}><ExternalLink />{a.preview.view}</Link></Button>
      )}
      {editing && <EditDialog card={card} base={base} onClose={(changed) => { setEditing(false); if (changed) onChanged(); }} />}
    </Shell>
  );
}

function EditDialog({ card, base, onClose }: { card: TxnPreviewCard; base: string; onClose: (changed: boolean) => void }) {
  const { a } = useA();
  const { f } = useF();
  const errText = useErrorText();
  const d = card.preview.draft ?? {};
  const p = card.preview;
  const [v, setV] = React.useState({
    type: p.type, product: d.product ?? p.product_name ?? "", quantity: p.quantity ?? d.quantity ?? "",
    unit_price: p.unit_price_baisa !== undefined ? (p.unit_price_baisa / 1000).toFixed(3) : d.unit_price ?? "",
    total: (p.total_baisa / 1000).toFixed(3), paid: (p.paid_baisa / 1000).toFixed(3),
    payment_method: p.payment_method === "credit" ? "cash" : p.payment_method, party: p.party_name ?? "",
  });
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const items = ["sale", "purchase", "sale_return"].includes(v.type);
  const set = (k: keyof typeof v) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setV({ ...v, [k]: e.target.value });

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await api(`${base}/ai/actions/${card.action_id}`, {
        method: "PATCH",
        body: {
          type: v.type, product: v.product || null, party: v.party || null, paid: v.paid || null,
          payment_method: v.payment_method,
          ...(items ? { quantity: v.quantity || null, unit_price: v.unit_price || null, total: null } : { total: v.total || null }),
        },
      });
      onClose(true);
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open onOpenChange={(o) => !o && onClose(false)}>
      <DialogContent closeLabel={a.preview.close}>
        <DialogHeader><DialogTitle>{a.preview.edit}</DialogTitle></DialogHeader>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field id="ed-type" label={a.preview.type}>
            <Select id="ed-type" value={v.type} onChange={set("type")}>
              {["sale", "purchase", "expense", "customer_payment", "supplier_payment", "other_income"].map((t) => <option key={t} value={t}>{f.types[t]}</option>)}
            </Select>
          </Field>
          {items && <Field id="ed-product" label={a.preview.product}><Input id="ed-product" value={v.product} onChange={set("product")} /></Field>}
          {items && <Field id="ed-qty" label={a.preview.qty}><Input id="ed-qty" inputMode="decimal" value={v.quantity} onChange={set("quantity")} data-testid="ed-qty" /></Field>}
          {items && <Field id="ed-unit" label={a.preview.unit}><Input id="ed-unit" inputMode="decimal" value={v.unit_price} onChange={set("unit_price")} /></Field>}
          {!items && <Field id="ed-total" label={a.preview.total}><Input id="ed-total" inputMode="decimal" value={v.total} onChange={set("total")} /></Field>}
          <Field id="ed-paid" label={a.preview.paid}><Input id="ed-paid" inputMode="decimal" value={v.paid} onChange={set("paid")} data-testid="ed-paid" /></Field>
          <Field id="ed-method" label={a.preview.method}>
            <Select id="ed-method" value={v.payment_method} onChange={set("payment_method")}>
              <option value="cash">{f.methods.cash}</option><option value="bank_transfer">{f.methods.bank_transfer}</option>
            </Select>
          </Field>
          <Field id="ed-party" label={a.preview.party}><Input id="ed-party" value={v.party} onChange={set("party")} data-testid="ed-party" /></Field>
        </div>
        {error && <p role="alert" className="text-sm text-danger">{error}</p>}
        <DialogFooter>
          <Button variant="secondary" onClick={() => onClose(false)}>{a.preview.close}</Button>
          <Button onClick={save} loading={busy} data-testid="ed-save">{a.preview.save}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// ================================================================================================ read cards
export function ResultCard({ card }: { card: Card }) {
  const { a, fmt, locale } = useA();
  const c = card as Record<string, any>;
  switch (card.kind) {
    case "summary":
    case "report":
      return (
        <Shell testId={`card-${card.kind}`} title={card.kind === "report" ? a.cards.report : a.cards.summary} icon={<Sparkles className="size-4" />}>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            <Stat label={a.cards.revenue} baisa={n(c.revenue_baisa)} />
            <Stat label={a.cards.expenses} baisa={n(c.expenses_baisa)} />
            <Stat label={a.cards.net} baisa={n(c.net_profit_baisa)} tone={n(c.net_profit_baisa) < 0 ? "bad" : "good"} />
            <Stat label={a.cards.cash} baisa={n(c.cash_balance_baisa)} />
            <Stat label={a.cards.receivables} baisa={n(c.receivables_baisa)} />
            <Stat label={a.cards.payables} baisa={n(c.payables_baisa)} />
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            {card.kind === "report" && (
              <Button size="sm" variant="soft" onClick={() => apiDownload(String(c.pdf_url).replace(/^\/api\/v1/, ""), "dafter-report.pdf")} data-testid="card-pdf">
                <Download />{a.cards.pdf}
              </Button>
            )}
            <Button asChild size="sm" variant="ghost"><Link href="/app">{a.cards.openDashboard}</Link></Button>
          </div>
        </Shell>
      );
    case "profit": {
      const p = c.pnl;
      return (
        <Shell testId="card-profit" title={a.cards.net} icon={<Sparkles className="size-4" />}>
          <Row label={a.cards.grossSales}><Money baisa={n(p.gross_sales)} /></Row>
          <Row label={a.cards.revenue}><Money baisa={n(p.total_revenue)} /></Row>
          <Row label={a.cards.cogs}><Money baisa={n(p.cogs)} /></Row>
          <Row label={a.cards.opex}><Money baisa={n(p.expenses)} /></Row>
          <Row label={a.cards.net} strong><Money baisa={n(p.net_profit)} /></Row>
        </Shell>
      );
    }
    case "expenses":
      return (
        <Shell testId="card-expenses" title={a.cards.opex}>
          {(c.categories as any[]).length === 0 ? <p className="text-sm text-muted">{a.cards.none}</p> :
            (c.categories as any[]).slice(0, 6).map((x) => (
              <Row key={x.name_ar} label={locale === "ar" ? x.name_ar : x.name_en}><Money baisa={n(x.total_baisa)} /></Row>
            ))}
          <Row label={a.preview.total} strong><Money baisa={n(c.total_baisa)} /></Row>
        </Shell>
      );
    case "list":
      return (
        <Shell testId={`card-${c.list}`} title={c.list === "sales" ? a.cards.sales : c.list === "receivables" ? a.cards.receivables : a.cards.payables}>
          {(c.rows as any[]).length === 0 ? <p className="text-sm text-muted">{a.cards.none}</p> : (
            <ul className="divide-y divide-border/60">
              {(c.rows as any[]).slice(0, 8).map((r) => (
                <li key={r.id ?? r.party_id} className="flex items-center justify-between gap-3 py-1.5 text-sm">
                  {c.list === "sales" ? (
                    <Link href={`/app/transactions/${r.id}`} className="min-w-0 truncate hover:underline"><bdi className="tabular text-muted">#{r.seq}</bdi> {r.label || r.party || ""}</Link>
                  ) : (
                    <Link href={`/app/parties/${r.party_id}`} className="min-w-0 truncate hover:underline">
                      {r.name} <span className="text-xs text-muted">· {fmt(a.cards.oldest, { d: r.oldest_days })}</span>
                    </Link>
                  )}
                  <Money baisa={n(r.total_baisa ?? r.amount_baisa)} className="font-semibold" />
                </li>
              ))}
            </ul>
          )}
          <Row label={a.preview.total} strong><Money baisa={n(c.sum_baisa)} /></Row>
        </Shell>
      );
    case "forecast":
      if (c.avg_cash_in_baisa !== undefined) { // Phase 3 card stored in older conversations
        return (
          <Shell testId="card-forecast" title={a.cards.forecast} icon={<TrendingUp className="size-4" />}>
            <Row label={a.cards.cash}><Money baisa={n(c.cash_now_baisa)} /></Row>
            <Row label={a.cards.projected} strong><Money baisa={n(c.projected_cash_baisa)} /></Row>
            <Row label={a.cards.range}><Money baisa={n(c.low_baisa)} /> – <Money baisa={n(c.high_baisa)} /></Row>
          </Shell>
        );
      }
      return <IntelCard c={c} />;
    case "status":
    case "profit_drivers":
    case "expense_reduction":
    case "price_review":
    case "liquidity":
      return <IntelCard c={c} />;
    case "risks":
      return (
        <Shell testId="card-risks" title={a.cards.risks} icon={<ShieldAlert className="size-4" />}>
          {(c.items as any[]).length === 0 ? <p className="text-sm text-success">{a.cards.noRisks}</p> : (
            <ul className="space-y-1.5">
              {(c.items as any[]).map((r) => (
                <li key={r.code} className={cn("flex items-start gap-2 rounded-lg px-3 py-2 text-sm",
                  r.severity === "critical" ? "bg-danger-bg text-danger" : r.severity === "serious" ? "bg-warning-bg text-warning" : "bg-muted-bg text-foreground")}>
                  <AlertTriangle className="mt-0.5 size-4 shrink-0" />{fmt(a.risk[r.code] ?? r.code, r)}
                </li>
              ))}
            </ul>
          )}
        </Shell>
      );
    case "opportunities":
      return (
        <Shell testId="card-opportunities" title={a.cards.opportunities} icon={<Lightbulb className="size-4" />}>
          {(c.items as any[]).length === 0 ? <p className="text-sm text-muted">{a.cards.none}</p> : (
            <ul className="space-y-1.5">
              {(c.items as any[]).map((r, i) => (
                <li key={i} className="flex items-start gap-2 rounded-lg bg-mint/60 px-3 py-2 text-sm">
                  <Lightbulb className="mt-0.5 size-4 shrink-0 text-primary" />
                  {fmt(a.opp[r.code] ?? r.code, { ...r, name: r.name ?? (locale === "ar" ? r.name_ar : r.name_en), names: (r.names ?? []).join("، ") })}
                </li>
              ))}
            </ul>
          )}
        </Shell>
      );
    case "financing":
      return (
        <Shell testId="card-financing" title={a.cards.financing}>
          <div className="flex items-center gap-4">
            <div className="grid size-20 shrink-0 place-items-center rounded-full border-4 border-primary/30 font-display text-2xl font-bold text-brand tabular">{c.score}</div>
            <div className="min-w-0 flex-1 space-y-1">
              {(c.factors as any[]).map((x) => (
                <div key={x.code} className="text-xs">
                  <div className="flex justify-between"><span>{a.factors[x.code] ?? x.code}</span><span className="tabular text-muted">{x.score}</span></div>
                  <div className="h-1.5 rounded-full bg-muted-bg"><div className="h-1.5 rounded-full bg-primary" style={{ width: `${x.score}%` }} /></div>
                </div>
              ))}
            </div>
          </div>
          <p className="mt-3 text-xs text-muted">{a.levels[c.level]} · {a.cards.financingNote}</p>
        </Shell>
      );
    case "pricing":
      return (
        <Shell testId="card-pricing" title={`${a.cards.pricing}${c.name ? ` — ${c.name}` : ""}`}>
          {c.status !== "ok" ? <p className="text-sm text-muted">{a.cards.unitCost}?</p> : (
            <>
              <Row label={a.cards.unitCost}><Money baisa={n(c.unit_cost_baisa)} /></Row>
              <Row label={a.cards.breakEven}><Money baisa={n(c.break_even_baisa)} /></Row>
              {c.current_price_baisa != null && <Row label={a.cards.current}><Money baisa={n(c.current_price_baisa)} /></Row>}
              <Row label={`${a.cards.suggested} (${c.margin_pct}%)`} strong><Money baisa={n(c.suggested_baisa)} /></Row>
            </>
          )}
          <Button asChild size="sm" variant="ghost" className="mt-2">
            <Link href={c.product_id ? `/app/pricing?product=${c.product_id}` : "/app/pricing"}>{a.cards.openPricing}</Link>
          </Button>
        </Shell>
      );
    case "product_cost":
      return c.status !== "ok" ? null : (
        <Shell testId="card-product-cost" title={`${a.cards.productCost} — ${c.name}`}>
          <Row label={a.cards.unitCost}><Money baisa={n(c.unit_cost_baisa)} /></Row>
          <Row label={a.cards.current}><Money baisa={n(c.price_baisa)} /></Row>
          <Row label={a.cards.margin} strong><Money baisa={n(c.unit_margin_baisa)} /></Row>
        </Shell>
      );
    case "products":
      return (
        <Shell testId="card-products" title={a.cards.products}>
          <p className="mb-1 text-xs font-semibold text-muted">{a.cards.best}</p>
          {(c.best_selling as any[]).slice(0, 3).map((s) => <Row key={s.name} label={s.name}><bdi className="tabular">{s.quantity_sold}</bdi></Row>)}
          <p className="mb-1 mt-3 text-xs font-semibold text-muted">{a.cards.mostProfitable}</p>
          {(c.most_profitable as any[]).slice(0, 3).map((s) => <Row key={s.name} label={s.name}><Money baisa={n(s.profit_baisa)} /></Row>)}
        </Shell>
      );
    case "trends": {
      const series = (c.series as any[]) ?? [];
      const max = Math.max(1, ...series.map((m) => n(m.revenue_baisa)));
      return (
        <Shell testId="card-trends" title={a.cards.trends} icon={c.direction === "down" ? <TrendingDown className="size-4" /> : <TrendingUp className="size-4" />}>
          <ul className="space-y-1">
            {series.map((m) => (
              <li key={m.month} className="grid grid-cols-[4.5rem_1fr_auto] items-center gap-2 text-xs">
                <bdi className="tabular text-muted">{m.month}</bdi>
                <div className="h-2 rounded-full bg-muted-bg"><div className="h-2 rounded-full bg-primary" style={{ width: `${(n(m.revenue_baisa) / max) * 100}%` }} /></div>
                <Money baisa={n(m.revenue_baisa)} />
              </li>
            ))}
          </ul>
        </Shell>
      );
    }
    case "saved":
      return (
        <Shell testId="card-saved" title={fmt(a.preview.saved, { seq: c.seq })} icon={<CheckCircle2 className="size-4 text-success" />} className="border-success/40 bg-success-bg/40">
          <div className="flex flex-wrap gap-2">
            <Button asChild size="sm" variant="soft"><Link href={`/app/transactions/${c.transaction_id}`}>{a.preview.view}</Link></Button>
            <Button asChild size="sm" variant="ghost"><Link href="/app">{a.cards.openDashboard}</Link></Button>
          </div>
        </Shell>
      );
    case "clarify":
      return (
        <div data-testid="card-clarify" className="mt-2 rounded-xl border border-dashed border-accent/50 bg-accent-bg/60 px-3 py-2 text-xs text-accent-ink">
          <b>{a.clarify.title}</b> — {a.clarify.hint}
        </div>
      );
    case "notice":
      return (
        <div data-testid="card-notice" className="mt-2 flex items-start gap-2 rounded-xl bg-warning-bg px-3 py-2 text-xs text-warning">
          <AlertTriangle className="mt-0.5 size-3.5 shrink-0" />{a.notice[String(c.code)] ?? String(c.code)}
        </div>
      );
    case "upgrade":
      return (
        <div data-testid="card-upgrade" className="mt-2 flex flex-wrap items-center gap-2 rounded-xl border border-accent/40 bg-accent-bg/60 px-3 py-2 text-xs text-accent-ink">
          <Sparkles className="size-3.5 shrink-0" />{a.upgrade.body}
          <Link href={typeof c.link === "string" && safeLink(c.link) === c.link ? c.link : "/app/subscription"} className="ms-auto font-semibold underline underline-offset-4">{a.upgrade.cta}</Link>
        </div>
      );
    default:
      return null;
  }
}

function Stat({ label, baisa, tone }: { label: string; baisa: number; tone?: "good" | "bad" }) {
  return (
    <div className="rounded-xl bg-muted-bg/60 px-3 py-2">
      <p className="text-[11px] text-muted">{label}</p>
      <p className={cn("font-display text-sm font-bold", tone === "bad" ? "text-danger" : "text-brand")}><Money baisa={baisa} /></p>
    </div>
  );
}
