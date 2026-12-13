"use client";
import * as React from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/ui/field";
import { Alert } from "@/components/ui/alert";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, useErrorText } from "@/components/finance/ui";
import { api } from "@/lib/api";
import { baisaToOmr, omrToBaisa, useBiz, type Product } from "@/lib/finance";
import { formatBaisa } from "@/lib/money";
import { useF } from "@/messages/finance";

export function ProductDialog({ open, onOpenChange, product, onSaved }: {
  open: boolean; onOpenChange: (o: boolean) => void; product?: Product | null; onSaved?: (p: Product) => void;
}) {
  const { f, locale } = useF();
  const { base } = useBiz();
  const qc = useQueryClient();
  const errText = useErrorText();
  const cats = useQuery({ queryKey: ["product-cats", base], enabled: !!base && open, queryFn: () => api<string[]>(`${base}/products/categories`) });
  const [v, setV] = React.useState(() => init(product));
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  // Reset the form each time the dialog opens (state adjustment during render, no effect needed).
  const [wasOpen, setWasOpen] = React.useState(open);
  if (open !== wasOpen) { setWasOpen(open); if (open) { setV(init(product)); setError(null); } }

  const price = omrToBaisa(v.price || "0");
  const cost = omrToBaisa(v.unit_cost || "0");
  const invalid = !v.name.trim() || price === null || cost === null || (v.track_inventory && !/^\d+(\.\d{1,3})?$/.test(v.stock_qty || "0"));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (invalid) return;
    setBusy(true); setError(null);
    const body = { ...v, category: v.category || null, stock_qty: v.track_inventory ? v.stock_qty || "0" : null,
      aliases: v.aliases.split(/[,،]/).map((s) => s.trim()).filter(Boolean) };
    try {
      const saved = product
        ? await api<Product>(`${base}/products/${product.id}`, { method: "PUT", body })
        : await api<Product>(`${base}/products`, { method: "POST", body });
      ["products", "product", "product-cats"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
      onSaved?.(saved); onOpenChange(false);
    } catch (err) { setError(errText(err)); } finally { setBusy(false); }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent closeLabel={f.common.close} className="max-h-[92vh] overflow-y-auto">
        <DialogHeader><DialogTitle>{product ? f.prod.edit : f.prod.add}</DialogTitle><DialogDescription>{f.prod.sub}</DialogDescription></DialogHeader>
        <form onSubmit={submit} className="mt-4 grid gap-3 sm:grid-cols-2" data-testid="product-form">
          <Field id="p-name" label={f.prod.name} className="sm:col-span-2">
            <Input id="p-name" value={v.name} maxLength={120} onChange={(e) => setV({ ...v, name: e.target.value })} required data-testid="p-name" />
          </Field>
          <Field id="p-kind" label={f.prod.kind}>
            <Select id="p-kind" value={v.kind} onChange={(e) => setV({ ...v, kind: e.target.value as Product["kind"], track_inventory: e.target.value === "service" ? false : v.track_inventory })}>
              <option value="product">{f.prod.kinds.product}</option><option value="service">{f.prod.kinds.service}</option>
            </Select>
          </Field>
          <Field id="p-unit" label={f.prod.unit}>
            <Select id="p-unit" value={v.unit} onChange={(e) => setV({ ...v, unit: e.target.value })}>
              {Object.entries(f.prod.units).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
            </Select>
          </Field>
          <Field id="p-price" label={f.prod.price} error={price === null ? f.common.invalidAmount : undefined}>
            <Input id="p-price" inputMode="decimal" dir="ltr" placeholder="0.000" value={v.price} onChange={(e) => setV({ ...v, price: e.target.value })} data-testid="p-price" />
          </Field>
          <Field id="p-cost" label={f.prod.cost} error={cost === null ? f.common.invalidAmount : undefined}
            hint={price !== null && cost !== null && price > 0 ? `${f.prod.margin}: ${formatBaisa(price - cost, locale)}` : undefined}>
            <Input id="p-cost" inputMode="decimal" dir="ltr" placeholder="0.000" value={v.unit_cost} onChange={(e) => setV({ ...v, unit_cost: e.target.value })} data-testid="p-cost" />
          </Field>
          <Field id="p-cat" label={`${f.prod.category} (${f.common.optional})`}>
            <Input id="p-cat" list="p-cat-list" value={v.category} maxLength={60} onChange={(e) => setV({ ...v, category: e.target.value })} />
            <datalist id="p-cat-list">{cats.data?.map((c) => <option key={c} value={c} />)}</datalist>
          </Field>
          {v.kind === "product" && (
            <div className="space-y-2">
              <label className="flex min-h-11 items-center gap-2 text-sm">
                <input type="checkbox" className="size-4 accent-[var(--primary)]" checked={v.track_inventory} onChange={(e) => setV({ ...v, track_inventory: e.target.checked })} data-testid="p-track" />
                {f.prod.track}
              </label>
              {v.track_inventory && <Input aria-label={f.prod.stock} inputMode="decimal" dir="ltr" placeholder={f.prod.stock} value={v.stock_qty} onChange={(e) => setV({ ...v, stock_qty: e.target.value })} data-testid="p-stock" />}
            </div>
          )}
          <Field id="p-aliases" label={`${f.prod.aliases}`} hint={f.prod.aliasesHint} className="sm:col-span-2">
            <Input id="p-aliases" value={v.aliases} onChange={(e) => setV({ ...v, aliases: e.target.value })} />
          </Field>
          {error && <Alert variant="danger" className="sm:col-span-2">{error}</Alert>}
          <DialogFooter className="sm:col-span-2">
            <Button type="button" variant="secondary" onClick={() => onOpenChange(false)}>{f.common.cancel}</Button>
            <Button type="submit" disabled={invalid} loading={busy} data-testid="p-save">{f.common.save}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function init(p?: Product | null) {
  return {
    name: p?.name ?? "", kind: p?.kind ?? ("product" as Product["kind"]), category: p?.category ?? "", unit: p?.unit ?? "piece",
    description: p?.description ?? "", price: p ? baisaToOmr(p.price_baisa) : "", unit_cost: p ? baisaToOmr(p.unit_cost_baisa) : "",
    track_inventory: p?.track_inventory ?? false, stock_qty: p?.stock_qty ? String(Number(p.stock_qty)) : "",
    aliases: p?.aliases.join("، ") ?? "",
  };
}
