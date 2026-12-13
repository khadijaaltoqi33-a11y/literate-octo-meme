"use client";
import * as React from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, ArrowRight, Calculator, Pencil, RotateCcw, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Alert } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/misc";
import { Money } from "@/components/ui/money";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { Kpi, PeriodFilter, TypeBadge, periodQuery, useErrorText, usePeriod } from "@/components/finance/ui";
import { ProductDialog } from "@/components/finance/product-form";
import { api } from "@/lib/api";
import { useBiz, type ProductDetail } from "@/lib/finance";
import { useF } from "@/messages/finance";

export default function ProductDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { f } = useF();
  const { base } = useBiz();
  const router = useRouter();
  const qc = useQueryClient();
  const errText = useErrorText();
  const [period, setPeriod] = usePeriod("all");
  const [edit, setEdit] = React.useState(false);
  const q = useQuery({ queryKey: ["product", base, id, period], enabled: !!base, placeholderData: (p) => p,
    queryFn: () => api<ProductDetail>(`${base}/products/${id}?${periodQuery(period)}`) });
  const p = q.data;

  async function act(path: string, method: "POST" | "DELETE") {
    if (method === "DELETE" && !window.confirm(f.prod.deleteConfirm)) return;
    try {
      await api(`${base}/products/${id}${path}`, { method });
      qc.invalidateQueries({ queryKey: ["products"] }); qc.invalidateQueries({ queryKey: ["product"] });
      toast.success(f.common.saved);
      if (method === "DELETE") router.push("/app/products");
    } catch (e) { toast.error(errText(e)); }
  }

  if (q.isError) return <Alert variant="danger">{errText(q.error)}</Alert>;
  if (!p) return <Skeleton className="h-64" />;
  const s = p.stats;
  return (
    <div className="mx-auto max-w-5xl space-y-4">
      <Link href="/app/products" className="inline-flex items-center gap-1 text-sm text-muted hover:text-primary"><ArrowRight className="size-4 ltr:-scale-x-100" />{f.prod.title}</Link>
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-brand" data-testid="product-name">{p.name}</h1>
          <div className="mt-1 flex flex-wrap gap-1.5">
            <Badge variant="brand">{f.prod.kinds[p.kind]}</Badge>{p.category && <Badge variant="outline">{p.category}</Badge>}
            {p.archived && <Badge>{f.prod.archived}</Badge>}
            {p.aliases.map((a) => <Badge key={a} variant="neutral">{a}</Badge>)}
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="secondary" onClick={() => setEdit(true)}><Pencil />{f.common.edit}</Button>
          <Button size="sm" variant="secondary" asChild><Link href={`/app/pricing?product=${p.id}`}><Calculator />{f.prod.usePricing}</Link></Button>
          {p.archived
            ? <Button size="sm" variant="secondary" onClick={() => act("/restore", "POST")}><RotateCcw />{f.prod.restore}</Button>
            : <Button size="sm" variant="secondary" onClick={() => act("/archive", "POST")} data-testid="archive"><Archive />{f.prod.archive}</Button>}
          {p.can_delete && <Button size="sm" variant="danger" onClick={() => act("", "DELETE")} data-testid="delete"><Trash2 />{f.prod.delete}</Button>}
        </div>
      </header>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Kpi label={f.prod.price} baisa={p.price_baisa} />
        <Kpi label={f.prod.cost} baisa={p.unit_cost_baisa} hint={p.unit_cost_baisa ? undefined : f.prod.noCost} />
        <Kpi label={f.prod.margin} baisa={p.unit_margin_baisa} hint={p.unit_margin_pct ? `${p.unit_margin_pct}%` : undefined} />
        <Kpi testId="stock" label={f.prod.stock} text={p.track_inventory ? `${Number(p.stock_qty)} ${f.prod.units[p.unit] ?? p.unit}` : "—"} />
      </div>

      <Card>
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
          <CardTitle className="text-base">{f.prod.profitability}</CardTitle>
          <PeriodFilter value={period} onChange={setPeriod} keys={["month", "quarter", "year", "all", "custom"]} />
        </CardHeader>
        <CardContent className="grid grid-cols-2 gap-3 md:grid-cols-5" data-testid="product-stats">
          <Kpi label={f.prod.soldQty} text={String(Number(s.quantity_sold))} />
          <Kpi label={f.prod.revenue} baisa={s.revenue_baisa} />
          <Kpi label={f.prod.totalCost} baisa={s.cost_baisa} />
          <Kpi label={f.prod.profit} baisa={s.profit_baisa} tone="brand" />
          <Kpi label={f.dash.kpi.margin} pct={s.margin_pct} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle className="text-base">{f.prod.history}</CardTitle></CardHeader>
        <CardContent>
          {p.history.length === 0 ? <p className="py-6 text-center text-sm text-muted">{f.dash.noData}</p> : (
            <Table>
              <THead><TR><TH>{f.common.no}</TH><TH>{f.common.date}</TH><TH>{f.common.type}</TH><TH>{f.common.qty}</TH><TH>{f.common.unitPrice}</TH><TH>{f.common.total}</TH></TR></THead>
              <TBody>{p.history.map((h) => (
                <TR key={h.transaction_id + h.seq} className={h.status === "voided" ? "opacity-50 line-through" : ""}>
                  <TD><Link className="text-primary hover:underline" href={`/app/transactions/${h.transaction_id}`}>#{h.seq}</Link></TD>
                  <TD className="tabular">{h.txn_date}</TD><TD><TypeBadge type={h.type} /></TD><TD className="tabular">{Number(h.quantity)}</TD>
                  <TD><Money baisa={h.unit_price_baisa} /></TD><TD><Money baisa={h.line_total_baisa} /></TD>
                </TR>
              ))}</TBody>
            </Table>
          )}
        </CardContent>
      </Card>
      <ProductDialog open={edit} onOpenChange={setEdit} product={p} />
    </div>
  );
}
