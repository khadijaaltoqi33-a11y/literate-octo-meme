"use client";
import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { toast } from "sonner";
import {
  Building2, Download, EyeOff, Lightbulb, Loader2, Lock, MapPinned, RefreshCw, ShoppingBasket, TriangleAlert, Wallet,
} from "lucide-react";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Chip, Skeleton } from "@/components/ui/misc";
import { Money } from "@/components/ui/money";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { compact, Legend, monthLabel, TipBox, ViewToggle } from "@/components/finance/charts";
import { Growth, Select, useErrorText } from "@/components/finance/ui";
import { PortalFrame } from "@/components/layout/portal-frame";
import { RegionMap, type MapMetric } from "@/components/p5/region-map";
import { api, apiDownload } from "@/lib/api";
import { formatBaisa } from "@/lib/money";
import type { EconMeta, EconOverview, EconRow } from "@/lib/portals";
import { cn } from "@/lib/utils";
import { useP5 } from "@/messages/p5";

type Filters = { source: "synthetic" | "live"; months: number; wilayat: string | null; sector: string | null };
const qs = (f: Filters, withFilters = true) =>
  `source=${f.source}&months=${f.months}` + (withFilters && f.wilayat ? `&wilayat=${f.wilayat}` : "") + (withFilters && f.sector ? `&sector=${f.sector}` : "");

export default function EconomyPage() {
  const { t } = useP5();
  return (
    <PortalFrame portal="economy" icon={Building2} title={t.eco.title} subtitle={t.eco.subtitle}>
      <Dashboard />
    </PortalFrame>
  );
}

function Dashboard() {
  const { t, fmt, L, m } = useP5();
  const errText = useErrorText();
  const qc = useQueryClient();
  const [f, setF] = React.useState<Filters>({ source: "synthetic", months: 12, wilayat: null, sector: null });
  const meta = useQuery({ queryKey: ["econ-meta"], queryFn: () => api<EconMeta>("/economy/meta") });
  const ov = useQuery({ queryKey: ["econ", qs(f)], queryFn: () => api<EconOverview>(`/economy/overview?${qs(f)}`), placeholderData: (p) => p });
  // The map always shows the whole region (same source and period); selecting a wilayat filters the rest.
  const region = useQuery({ queryKey: ["econ", qs(f, false)], queryFn: () => api<EconOverview>(`/economy/overview?${qs(f, false)}`), placeholderData: (p) => p });
  const [exporting, setExporting] = React.useState(false);
  const refresh = useMutation({
    mutationFn: () => api("/economy/refresh-live", { method: "POST" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["econ"] }); toast.success(t.eco.refreshed); },
    onError: (e) => toast.error(errText(e)),
  });
  const d = ov.data, k = d?.meta.k ?? meta.data?.k ?? 5;
  const set = (p: Partial<Filters>) => setF((x) => ({ ...x, ...p }));
  const canExport = meta.data?.license.features.includes("institutional_reports");

  if (meta.isError) return <Alert variant="danger">{errText(meta.error)}</Alert>;
  return (
    <div className="space-y-6" data-testid="econ-dashboard">
      {f.source === "synthetic" ? (
        <div data-testid="synthetic-banner" className="flex items-center gap-3 rounded-2xl border-2 border-dashed border-accent bg-accent-bg px-4 py-3 text-sm font-semibold text-accent-ink">
          <TriangleAlert className="size-5 shrink-0" />{d?.meta.label ? L(d.meta.label) : t.eco.synthetic}
        </div>
      ) : <Alert variant="info">{t.eco.liveNote}</Alert>}

      {/* filters: one row above the charts */}
      <Card>
        <CardContent className="flex flex-wrap items-end gap-4 p-4">
          <div>
            <p className="mb-1.5 text-xs text-muted">{t.eco.source}</p>
            <div className="flex gap-1.5">{(meta.data?.sources ?? ["synthetic"]).map((s) => (
              <Chip key={s} selected={f.source === s} onClick={() => set({ source: s })} className="min-h-9 px-3 text-xs" data-testid={`src-${s}`}>{t.eco.sources[s]}</Chip>
            ))}</div>
          </div>
          <div>
            <p className="mb-1.5 text-xs text-muted">{t.eco.period}</p>
            <div className="flex gap-1.5">{(meta.data?.periods ?? [6, 12, 24]).map((n) => (
              <Chip key={n} selected={f.months === n} onClick={() => set({ months: n })} className="min-h-9 px-3 text-xs">{fmt(t.eco.months, { n })}</Chip>
            ))}</div>
          </div>
          <label className="text-xs text-muted">{t.eco.wilayat}
            <Select className="mt-1.5 h-9 min-w-40 text-sm" value={f.wilayat ?? ""} onChange={(e) => set({ wilayat: e.target.value || null })} data-testid="f-wilayat">
              <option value="">{t.eco.allW}</option>
              {meta.data?.wilayats.map((w) => <option key={w} value={w}>{m.wilayats[w] ?? w}</option>)}
            </Select>
          </label>
          <label className="text-xs text-muted">{t.eco.sector}
            <Select className="mt-1.5 h-9 min-w-40 text-sm" value={f.sector ?? ""} onChange={(e) => set({ sector: e.target.value || null })} data-testid="f-sector">
              <option value="">{t.eco.allS}</option>
              {meta.data?.sectors.map((s) => <option key={s} value={s}>{m.categories[s] ?? s}</option>)}
            </Select>
          </label>
          <div className="ms-auto flex flex-wrap gap-2">
            {f.source === "live" && (
              <Button variant="ghost" size="sm" onClick={() => refresh.mutate()} disabled={refresh.isPending}>
                {refresh.isPending ? <Loader2 className="size-4 animate-spin" /> : <RefreshCw className="size-4" />}{t.eco.refresh}</Button>
            )}
            {canExport && (
              <Button variant="secondary" size="sm" disabled={exporting} data-testid="econ-export" onClick={async () => {
                setExporting(true);
                try { await apiDownload(`/economy/export.csv?source=${f.source}&months=${f.months}`, "dafter-region.csv"); }
                catch (e) { toast.error(errText(e)); } finally { setExporting(false); }
              }}>{exporting ? <Loader2 className="size-4 animate-spin" /> : <Download className="size-4" />}{t.eco.export}</Button>
            )}
          </div>
        </CardContent>
      </Card>

      <p className="flex items-start gap-2 text-xs text-muted" data-testid="privacy-note"><Lock className="mt-0.5 size-3.5 shrink-0" />{fmt(t.eco.privacy, { k })}</p>

      {ov.isError ? <Alert variant="danger">{errText(ov.error)}</Alert> : !d ? <Skeleton className="h-96" /> : d.suppressed_all ? (
        <Alert variant="warning" data-testid="econ-suppressed-all">{fmt(t.eco.allSuppressed, { k })}</Alert>
      ) : (
        <div className={cn("space-y-6 transition-opacity", ov.isFetching && "opacity-60")}>
          <Kpis d={d} />
          <div className="grid gap-6 lg:grid-cols-[1.1fr_1fr]">
            <MapCard rows={region.data?.wilayats ?? []} selected={f.wilayat} onSelect={(w) => set({ wilayat: w })} k={k} />
            <WilayatBars rows={d.wilayats} k={k} />
          </div>
          <SectorTable rows={d.sectors} k={k} />
          <TrendCard d={d} />
          <div className="grid gap-6 lg:grid-cols-2">
            <ChallengesCard d={d} />
            <DemandCard d={d} />
          </div>
          <div className="grid gap-6 lg:grid-cols-2">
            <OppsCard d={d} />
            <NeedsCard d={d} k={k} />
          </div>
          <MatrixCard d={d} />
          <p className="text-xs text-muted" data-testid="suppression-stats">
            {fmt(t.eco.suppressionStats, { a: d.suppression.groups_suppressed, b: d.suppression.matrix_cells_hidden_or_empty, c: d.suppression.complementary })}
            {" · "}{d.meta.period.from} → {d.meta.period.to}
          </p>
        </div>
      )}
    </div>
  );
}

function Hidden({ k }: { k: number }) {
  const { t, fmt } = useP5();
  return <span className="inline-flex items-center gap-1 text-xs text-muted" data-testid="suppressed"><EyeOff className="size-3.5" />{fmt(t.eco.hidden, { k })}</span>;
}
const Pct = ({ v }: { v: string | null | undefined }) => (v == null ? <span className="text-muted">—</span> : <bdi dir="ltr" className="tabular">{v}%</bdi>);

function Kpis({ d }: { d: EconOverview }) {
  const { t, fmt } = useP5();
  const x = d.total;
  const tile = (label: string, value: React.ReactNode, sub?: React.ReactNode) => (
    <div className="rounded-2xl border border-border bg-card p-4">
      <p className="text-xs text-muted">{label}</p>
      <p className="mt-1 break-words font-display text-lg font-semibold xl:text-xl">{value}</p>
      {sub && <div className="mt-1 text-xs text-muted">{sub}</div>}
    </div>
  );
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-5" data-testid="econ-kpis">
      {tile(t.eco.kpi.businesses, <span className="tabular">{x.businesses}</span>)}
      {tile(t.eco.kpi.revenue, <Money baisa={x.revenue_baisa ?? 0} />)}
      {tile(t.eco.kpi.growth, <Growth pct={x.revenue_growth_pct ?? null} />)}
      {tile(t.eco.kpi.expenseRatio, <Pct v={x.expense_ratio_pct} />)}
      {tile(t.eco.kpi.need, x.financing_need_baisa == null ? "—" : <Money baisa={x.financing_need_baisa} />,
        x.need_businesses != null && fmt(t.eco.kpi.needN, { n: x.need_businesses }))}
    </div>
  );
}

function MapCard({ rows, selected, onSelect, k }: { rows: EconRow[]; selected: string | null; onSelect: (w: string | null) => void; k: number }) {
  const { t, fmt, m, locale } = useP5();
  const [metric, setMetric] = React.useState<MapMetric>("businesses");
  const format = (v: number) => metric === "businesses" ? String(v) : metric === "revenue_growth_pct" ? `${v > 0 ? "+" : ""}${v.toFixed(1)}%` : compact(v / 1000, locale);
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><MapPinned className="size-5 text-primary" />{t.eco.map}</CardTitle>
        <CardDescription>{t.eco.mapNote}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label={t.eco.mapMetric}>
          {(["businesses", "revenue_growth_pct", "financing_need_baisa"] as MapMetric[]).map((x) => (
            <Chip key={x} selected={metric === x} onClick={() => setMetric(x)} className="min-h-8 px-3 text-xs" data-testid={`map-metric-${x}`}>{t.eco.metrics[x]}</Chip>
          ))}
        </div>
        <RegionMap rows={rows} metric={metric} selected={selected} onSelect={onSelect} label={t.eco.map} format={format}
          hiddenLabel={fmt(t.eco.hidden, { k })} names={m.wilayats} />
        <div className="flex flex-wrap items-center gap-3 text-xs text-muted">
          {metric === "revenue_growth_pct" ? (
            <span className="flex items-center gap-1.5"><span className="h-2.5 w-16 rounded-sm" style={{ background: "linear-gradient(90deg, var(--chart-out), var(--muted-bg), var(--chart-in))" }} />− 0 +</span>
          ) : (
            <span className="flex items-center gap-1.5"><span className="h-2.5 w-16 rounded-sm" style={{ background: "linear-gradient(90deg, color-mix(in oklab, var(--chart-in) 14%, var(--card)), var(--chart-in))" }} />{t.eco.metrics[metric]}</span>
          )}
          <span className="flex items-center gap-1.5"><svg width="16" height="10" aria-hidden><rect width="16" height="10" fill="url(#hatch)" /></svg>{t.eco.hiddenShort}</span>
        </div>
      </CardContent>
    </Card>
  );
}

function HBar({ label, value, max, display, hidden, k, testId }: { label: string; value: number; max: number; display: React.ReactNode; hidden?: boolean; k: number; testId?: string }) {
  return (
    <li className="grid grid-cols-[minmax(0,9rem)_1fr_auto] items-center gap-3 text-sm" data-testid={testId}>
      <span className="truncate">{label}</span>
      {hidden ? <span className="h-2.5 rounded-full bg-[repeating-linear-gradient(45deg,var(--muted-bg)_0_4px,var(--border)_4px_6px)]" /> : (
        <span className="h-2.5 overflow-hidden rounded-full bg-muted-bg">
          <span className="block h-full rounded-full bg-[var(--chart-in)]" style={{ width: `${max ? Math.max(2, (value / max) * 100) : 0}%` }} />
        </span>
      )}
      <span className="min-w-16 text-end">{hidden ? <Hidden k={k} /> : display}</span>
    </li>
  );
}

function WilayatBars({ rows, k }: { rows: EconRow[]; k: number }) {
  const { t, m } = useP5();
  const max = Math.max(0, ...rows.map((r) => r.businesses ?? 0));
  return (
    <Card>
      <CardHeader><CardTitle>{t.eco.byWilayat}</CardTitle></CardHeader>
      <CardContent>
        <ul className="space-y-3" data-testid="wilayat-bars">
          {[...rows].sort((a, b) => (b.businesses ?? -1) - (a.businesses ?? -1)).map((r) => (
            <HBar key={r.wilayat} label={m.wilayats[r.wilayat!] ?? r.wilayat!} value={r.businesses ?? 0} max={max} hidden={r.suppressed} k={k}
              display={<span className="tabular">{r.businesses} <span className="text-xs text-muted">({r.share_of_businesses_pct}%)</span></span>} />
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}

function SectorTable({ rows, k }: { rows: EconRow[]; k: number }) {
  const { t, m, locale } = useP5();
  const max = Math.max(0, ...rows.map((r) => r.revenue_baisa ?? 0));
  return (
    <Card>
      <CardHeader><CardTitle>{t.eco.bySector}</CardTitle></CardHeader>
      <CardContent className="overflow-x-auto">
        <Table data-testid="sector-table">
          <THead><TR><TH>{t.eco.sector}</TH><TH>{t.eco.kpi.businesses}</TH><TH className="w-1/3">{t.eco.kpi.revenue}</TH><TH>{t.eco.revenueShare}</TH><TH>{t.eco.growth}</TH><TH>{t.eco.kpi.expenseRatio}</TH></TR></THead>
          <TBody>{[...rows].sort((a, b) => (b.revenue_baisa ?? -1) - (a.revenue_baisa ?? -1)).map((r) => (
            <TR key={r.sector}>
              <TD className="font-medium">{m.categories[r.sector!] ?? r.sector}</TD>
              {r.suppressed ? <TD colSpan={5}><Hidden k={k} /></TD> : <>
                <TD className="tabular">{r.businesses}</TD>
                <TD><div className="flex items-center gap-2"><span className="h-2 rounded-full bg-[var(--chart-in)]" style={{ width: `${max ? Math.max(3, ((r.revenue_baisa ?? 0) / max) * 100) : 0}%` }} />
                  <span className="whitespace-nowrap text-xs">{compact((r.revenue_baisa ?? 0) / 1000, locale)}</span></div></TD>
                <TD><Pct v={r.share_of_revenue_pct} /></TD>
                <TD><Growth pct={r.revenue_growth_pct ?? null} /></TD>
                <TD><Pct v={r.expense_ratio_pct} /></TD>
              </>}
            </TR>
          ))}</TBody>
        </Table>
      </CardContent>
    </Card>
  );
}

function TrendCard({ d }: { d: EconOverview }) {
  const { t, locale } = useP5();
  const [table, setTable] = React.useState(false);
  const rows = d.monthly.map((x) => ({ ...x, label: monthLabel(x.month, locale), rev: x.revenue_baisa / 1000, exp: x.expenses_baisa / 1000 }));
  return (
    <Card>
      <CardHeader><CardTitle>{t.eco.trend}</CardTitle></CardHeader>
      <CardContent>
        <div className="mb-2 flex items-center justify-between">
          <Legend items={[{ color: "var(--chart-in)", label: t.pp.chart.revenue }, { color: "var(--chart-out)", label: t.pp.chart.expenses }]} />
          <ViewToggle table={table} setTable={setTable} />
        </div>
        {table ? (
          <Table>
            <THead><TR><TH>{locale === "ar" ? "الشهر" : "Month"}</TH><TH>{t.pp.chart.revenue}</TH><TH>{t.pp.chart.expenses}</TH><TH>{t.eco.kpi.expenseRatio}</TH><TH>{t.eco.expIndex}</TH></TR></THead>
            <TBody>{d.monthly.map((x) => <TR key={x.month}><TD>{x.month}</TD><TD><Money baisa={x.revenue_baisa} /></TD><TD><Money baisa={x.expenses_baisa} /></TD><TD><Pct v={x.expense_ratio_pct} /></TD><TD className="tabular">{x.expense_index ?? "—"}</TD></TR>)}</TBody>
          </Table>
        ) : (
          <div className="h-64" role="img" aria-label={t.eco.trend}>
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={rows} margin={{ top: 8, right: 8, left: 4, bottom: 0 }}>
                <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
                <XAxis dataKey="label" reversed={locale === "ar"} tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: "var(--muted)" }} interval="preserveStartEnd" />
                <YAxis orientation={locale === "ar" ? "right" : "left"} tickLine={false} axisLine={false} width={48} tick={{ fontSize: 11, fill: "var(--muted)" }} tickFormatter={(v) => compact(v, locale)} />
                <Tooltip cursor={{ stroke: "var(--border)" }} content={({ active, payload }) => {
                  const p = active && (payload?.[0]?.payload as (typeof rows)[number] | undefined);
                  if (!p) return null;
                  return <TipBox title={p.month} rows={[{ label: t.pp.chart.revenue, baisa: p.revenue_baisa, color: "var(--chart-in)" }, { label: t.pp.chart.expenses, baisa: p.expenses_baisa, color: "var(--chart-out)" }]} />;
                }} />
                <Line dataKey="rev" stroke="var(--chart-in)" strokeWidth={2} dot={false} activeDot={{ r: 4 }} isAnimationActive={false} />
                <Line dataKey="exp" stroke="var(--chart-out)" strokeWidth={2} dot={false} activeDot={{ r: 4 }} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function ChallengesCard({ d }: { d: EconOverview }) {
  const { t } = useP5();
  const max = Math.max(0, ...d.challenges.map((c) => Number(c.share_pct)));
  return (
    <Card>
      <CardHeader><CardTitle className="flex items-center gap-2"><TriangleAlert className="size-5 text-primary" />{t.eco.challenges}</CardTitle><CardDescription>{t.eco.challengesNote}</CardDescription></CardHeader>
      <CardContent>
        <ul className="space-y-3" data-testid="challenges">
          {d.challenges.map((c) => (
            <HBar key={c.challenge} label={t.eco.challengeNames[c.challenge] ?? c.challenge} value={Number(c.share_pct)} max={max} k={d.meta.k}
              display={<Pct v={c.share_pct} />} />
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}

function DemandCard({ d }: { d: EconOverview }) {
  const { t, m } = useP5();
  return (
    <Card>
      <CardHeader><CardTitle className="flex items-center gap-2"><ShoppingBasket className="size-5 text-primary" />{t.eco.demand}</CardTitle><CardDescription>{t.eco.demandNote}</CardDescription></CardHeader>
      <CardContent>
        <Table data-testid="demand">
          <THead><TR><TH>{t.eco.sector}</TH><TH>{t.eco.txGrowth}</TH><TH>{t.eco.growth}</TH></TR></THead>
          <TBody>{d.demand.map((x) => (
            <TR key={x.sector}><TD>{m.categories[x.sector] ?? x.sector}</TD><TD><Growth pct={x.transactions_growth_pct} /></TD><TD><Growth pct={x.revenue_growth_pct} /></TD></TR>
          ))}</TBody>
        </Table>
      </CardContent>
    </Card>
  );
}

function OppsCard({ d }: { d: EconOverview }) {
  const { t, m } = useP5();
  return (
    <Card>
      <CardHeader><CardTitle className="flex items-center gap-2"><Lightbulb className="size-5 text-primary" />{t.eco.opps}</CardTitle><CardDescription>{t.eco.oppsRule}</CardDescription></CardHeader>
      <CardContent>
        {d.opportunities.length === 0 ? <p className="text-sm text-muted">{t.eco.noOpps}</p> : (
          <ul className="space-y-2" data-testid="opportunities">
            {d.opportunities.map((o) => (
              <li key={`${o.wilayat}-${o.sector}`} className="flex flex-wrap items-center gap-2 rounded-xl border border-border px-3 py-2 text-sm">
                <span className="font-medium">{m.categories[o.sector] ?? o.sector}</span><span className="text-muted">·</span><span>{m.wilayats[o.wilayat] ?? o.wilayat}</span>
                <span className="ms-auto flex items-center gap-3 text-xs"><span className="text-muted">{t.eco.growth}</span><Growth pct={o.revenue_growth_pct} />
                  <span className="text-muted">{t.eco.txGrowth}</span><Growth pct={o.transactions_growth_pct} /></span>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

function NeedsCard({ d, k }: { d: EconOverview; k: number }) {
  const { t, m, locale } = useP5();
  const max = Math.max(0, ...d.wilayats.map((w) => w.financing_need_baisa ?? 0));
  return (
    <Card>
      <CardHeader><CardTitle className="flex items-center gap-2"><Wallet className="size-5 text-primary" />{t.eco.needs}</CardTitle><CardDescription>{t.eco.needsNote}</CardDescription></CardHeader>
      <CardContent>
        <ul className="space-y-3" data-testid="needs">
          {d.wilayats.map((w) => (
            <HBar key={w.wilayat} label={m.wilayats[w.wilayat!] ?? w.wilayat!} value={w.financing_need_baisa ?? 0} max={max} hidden={w.suppressed} k={k}
              display={<span className="whitespace-nowrap text-xs">{formatBaisa(w.financing_need_baisa ?? 0, locale).replace(/\.000/, "")} <span className="text-muted">({w.need_businesses})</span></span>} />
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}

function MatrixCard({ d }: { d: EconOverview }) {
  const { t, m } = useP5();
  const ws = [...new Set(d.matrix.map((c) => c.wilayat!))];
  const ss = [...new Set(d.matrix.map((c) => c.sector!))];
  const cell = (w: string, s: string) => d.matrix.find((c) => c.wilayat === w && c.sector === s);
  return (
    <Card>
      <CardHeader><CardTitle>{t.eco.matrix}</CardTitle></CardHeader>
      <CardContent className="overflow-x-auto">
        <table className="w-full min-w-[720px] border-separate border-spacing-0.5 text-xs" data-testid="econ-matrix">
          <thead><tr><th />{ss.map((s) => <th key={s} className="px-1 pb-1 text-center font-medium text-muted">{m.categories[s] ?? s}</th>)}</tr></thead>
          <tbody>{ws.map((w) => (
            <tr key={w}>
              <th className="whitespace-nowrap pe-2 text-start font-medium">{m.wilayats[w] ?? w}</th>
              {ss.map((s) => {
                const c = cell(w, s);
                const g = c && !c.suppressed && c.revenue_growth_pct != null ? Number(c.revenue_growth_pct) : null;
                const bg = g === null ? undefined : `color-mix(in oklab, ${g >= 0 ? "var(--chart-in)" : "var(--chart-out)"} ${Math.round(12 + Math.min(1, Math.abs(g) / 20) * 60)}%, var(--card))`;
                return (
                  <td key={s} className={cn("h-9 rounded-md text-center tabular", (!c || c.suppressed) && "bg-[repeating-linear-gradient(45deg,var(--muted-bg)_0_4px,var(--border)_4px_6px)] text-muted")}
                    style={{ background: bg }} title={c?.suppressed ? t.eco.hiddenShort : undefined}>
                    {!c ? "" : c.suppressed ? <EyeOff className="mx-auto size-3.5" aria-label={t.eco.hiddenShort} /> : g === null ? "—" : <bdi dir="ltr">{g > 0 ? "+" : ""}{c.revenue_growth_pct}%</bdi>}
                  </td>
                );
              })}
            </tr>
          ))}</tbody>
        </table>
      </CardContent>
    </Card>
  );
}

