"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Download, FileSpreadsheet, Filter, Plus, Search, Upload, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/misc";
import { Money } from "@/components/ui/money";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { Select, TypeBadge, useErrorText } from "@/components/finance/ui";
import { api, apiDownload } from "@/lib/api";
import { TXN_TYPES, useBiz, useCategories, type TxnPage } from "@/lib/finance";
import { useF } from "@/messages/finance";
import { cn } from "@/lib/utils";

const LIMIT = 25;
const FILTER_KEYS = ["q", "type", "status", "date_from", "date_to", "category_id", "payment_method", "open_only", "party_id", "product_id"] as const;

export default function TransactionsPage() {
  return <React.Suspense><TransactionsInner /></React.Suspense>;
}

function TransactionsInner() {
  const { f, fmt, locale } = useF();
  const { base, isDemo } = useBiz();
  const router = useRouter();
  const sp = useSearchParams();
  const errText = useErrorText();
  const cats = useCategories();
  const [showFilters, setShowFilters] = React.useState(false);
  const [q, setQ] = React.useState(sp.get("q") ?? "");
  const offset = Number(sp.get("offset") ?? 0);

  const filters = new URLSearchParams();
  FILTER_KEYS.forEach((k) => { const v = sp.get(k); if (v) filters.set(k, v); });
  const fq = filters.toString();

  const setParam = (patch: Record<string, string | null>) => {
    const n = new URLSearchParams(sp.toString());
    Object.entries(patch).forEach(([k, v]) => (v ? n.set(k, v) : n.delete(k)));
    if (!("offset" in patch)) n.delete("offset");
    router.replace(`/app/transactions?${n.toString()}`, { scroll: false });
  };

  React.useEffect(() => {
    const id = setTimeout(() => { if ((sp.get("q") ?? "") !== q) setParam({ q: q || null }); }, 350);
    return () => clearTimeout(id);
  }); // debounce search into the URL

  const page = useQuery({
    queryKey: ["transactions", base, fq, offset], enabled: !!base, placeholderData: keepPreviousData,
    queryFn: () => api<TxnPage>(`${base}/transactions?${fq}${fq ? "&" : ""}limit=${LIMIT}&offset=${offset}`),
  });
  const data = page.data;

  async function exportAs(format: "csv" | "xlsx") {
    try {
      await apiDownload(`${base}/transactions/export?format=${format}&lang=${locale}${fq ? "&" + fq : ""}`, `transactions.${format}`);
    } catch (e) { toast.error(errText(e)); }
  }

  const active = FILTER_KEYS.filter((k) => k !== "q" && sp.get(k)).length;

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-brand">{f.tx.title}</h1>
          <p className="text-sm text-muted">{f.tx.sub} {isDemo && <Badge variant="gold">{f.common.demoBadge}</Badge>}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" size="sm" onClick={() => exportAs("csv")} data-testid="export-csv"><Download />{f.tx.exportCsv}</Button>
          <Button variant="secondary" size="sm" onClick={() => exportAs("xlsx")} data-testid="export-xlsx"><FileSpreadsheet />{f.tx.exportXlsx}</Button>
          <Button variant="secondary" size="sm" asChild><Link href="/app/transactions/import"><Upload />{f.tx.import}</Link></Button>
          <Button size="sm" asChild><Link href="/app/transactions/new" data-testid="new-transaction"><Plus />{f.tx.new}</Link></Button>
        </div>
      </header>

      <Card>
        <CardContent className="space-y-3 pt-5">
          <div className="flex flex-wrap gap-2">
            <div className="relative min-w-60 flex-1">
              <Search className="pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2 text-muted" aria-hidden />
              <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={f.tx.searchPh} aria-label={f.common.search} className="ps-9" data-testid="txn-search" />
            </div>
            <Button variant={showFilters || active ? "soft" : "secondary"} onClick={() => setShowFilters((s) => !s)} aria-expanded={showFilters}>
              <Filter />{f.tx.filters}{active ? ` (${active})` : ""}
            </Button>
            {(active > 0 || q) && <Button variant="ghost" onClick={() => { setQ(""); router.replace("/app/transactions"); }}><X />{f.tx.clear}</Button>}
          </div>
          {showFilters && (
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" data-testid="txn-filters">
              <label className="space-y-1 text-xs text-muted">{f.common.from}
                <Input type="date" value={sp.get("date_from") ?? ""} onChange={(e) => setParam({ date_from: e.target.value || null })} data-testid="filter-from" />
              </label>
              <label className="space-y-1 text-xs text-muted">{f.common.to}
                <Input type="date" value={sp.get("date_to") ?? ""} onChange={(e) => setParam({ date_to: e.target.value || null })} data-testid="filter-to" />
              </label>
              <label className="space-y-1 text-xs text-muted">{f.common.type}
                <Select value={sp.get("type") ?? ""} onChange={(e) => setParam({ type: e.target.value || null })} data-testid="filter-type">
                  <option value="">{f.common.all}</option>
                  {TXN_TYPES.map((t) => <option key={t} value={t}>{f.types[t]}</option>)}
                </Select>
              </label>
              <label className="space-y-1 text-xs text-muted">{f.common.category}
                <Select value={sp.get("category_id") ?? ""} onChange={(e) => setParam({ category_id: e.target.value || null })} data-testid="filter-category">
                  <option value="">{f.common.all}</option>
                  {cats.data?.map((c) => <option key={c.id} value={c.id}>{locale === "ar" ? c.name_ar : c.name_en} ({c.kind === "expense" ? f.types.expense : f.types.other_income})</option>)}
                </Select>
              </label>
              <label className="space-y-1 text-xs text-muted">{f.common.method}
                <Select value={sp.get("payment_method") ?? ""} onChange={(e) => setParam({ payment_method: e.target.value || null })}>
                  <option value="">{f.common.all}</option>
                  {Object.entries(f.methods).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </Select>
              </label>
              <label className="space-y-1 text-xs text-muted">{f.common.status}
                <Select value={sp.get("status") ?? ""} onChange={(e) => setParam({ status: e.target.value || null })}>
                  <option value="">{f.common.all}</option>
                  {Object.entries(f.status).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </Select>
              </label>
              <label className="flex items-center gap-2 self-end pb-3 text-sm">
                <input type="checkbox" className="size-4 accent-[var(--primary)]" checked={sp.get("open_only") === "true"}
                  onChange={(e) => setParam({ open_only: e.target.checked ? "true" : null })} />{f.tx.openOnly}
              </label>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        {!data ? (
          <CardContent className="space-y-2 pt-5">{Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-10" />)}</CardContent>
        ) : data.items.length === 0 ? (
          <CardContent className="py-12 text-center text-muted">{f.tx.empty}</CardContent>
        ) : (
          <>
            <div className="hidden md:block">
              <Table data-testid="txn-table">
                <THead><TR>
                  <TH>{f.common.no}</TH><TH>{f.common.date}</TH><TH>{f.common.type}</TH><TH>{f.common.product}</TH><TH>{f.common.party}</TH>
                  <TH>{f.common.total}</TH><TH>{f.common.paid}</TH><TH>{f.common.outstanding}</TH><TH>{f.common.method}</TH>
                </TR></THead>
                <TBody>
                  {data.items.map((t) => (
                    <TR key={t.id} className={cn("cursor-pointer hover:bg-mint/30", t.status === "voided" && "opacity-60")}
                      onClick={() => router.push(`/app/transactions/${t.id}`)}>
                      <TD><Link href={`/app/transactions/${t.id}`} className="font-medium text-primary hover:underline" onClick={(e) => e.stopPropagation()}>#{t.seq}</Link></TD>
                      <TD className="whitespace-nowrap tabular">{t.txn_date}</TD>
                      <TD><div className="flex flex-wrap items-center gap-1"><TypeBadge type={t.type} />
                        {t.status === "voided" && <Badge variant="danger">{t.superseded_by_id ? f.tx.correctedTag : f.tx.voidedTag}</Badge>}</div></TD>
                      <TD className="max-w-52 truncate" title={t.description}>
                        {t.product_name ?? (locale === "ar" ? t.category_name_ar : t.category_name_en) ?? t.description ?? "—"}
                        {t.items_count > 1 && <span className="text-xs text-muted"> +{t.items_count - 1}</span>}
                        {t.quantity && t.items_count === 1 && t.product_name && <span className="text-xs text-muted"> × {Number(t.quantity)}</span>}
                      </TD>
                      <TD className="max-w-36 truncate">{t.party_name ?? "—"}</TD>
                      <TD className="font-medium"><Money baisa={t.total_baisa} /></TD>
                      <TD><Money baisa={t.paid_total_baisa} /></TD>
                      <TD>{t.outstanding_baisa ? <Money baisa={t.outstanding_baisa} className="text-warning font-medium" /> : <span className="text-muted">—</span>}</TD>
                      <TD className="text-xs">{f.methods[t.payment_method]}</TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            </div>
            <ul className="divide-y divide-border md:hidden">
              {data.items.map((t) => (
                <li key={t.id}>
                  <Link href={`/app/transactions/${t.id}`} className={cn("flex items-center gap-3 px-4 py-3", t.status === "voided" && "opacity-60")}>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1.5"><TypeBadge type={t.type} /><span className="text-xs text-muted">#{t.seq} · {t.txn_date}</span></div>
                      <p className="mt-1 truncate text-sm">{t.product_name ?? t.description ?? t.party_name ?? "—"}</p>
                    </div>
                    <div className="text-end">
                      <Money baisa={t.total_baisa} className="font-semibold" />
                      {t.outstanding_baisa > 0 && <p className="text-xs text-warning"><Money baisa={t.outstanding_baisa} /></p>}
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border px-4 py-3 text-sm">
              <span className="text-muted" data-testid="txn-count">
                {data.total} {f.common.results} · {f.tx.sum}: <Money baisa={data.sum_total_baisa} className="font-medium text-foreground" />
              </span>
              <div className="flex items-center gap-2">
                <Button variant="secondary" size="sm" disabled={offset === 0} onClick={() => setParam({ offset: String(Math.max(0, offset - LIMIT)) })}>{f.common.prev}</Button>
                <span className="text-xs text-muted tabular">{fmt("{a}–{b}", { a: offset + 1, b: Math.min(offset + LIMIT, data.total) })} {f.common.of} {data.total}</span>
                <Button variant="secondary" size="sm" disabled={offset + LIMIT >= data.total} onClick={() => setParam({ offset: String(offset + LIMIT) })}>{f.common.next}</Button>
              </div>
            </div>
          </>
        )}
      </Card>
    </div>
  );
}
