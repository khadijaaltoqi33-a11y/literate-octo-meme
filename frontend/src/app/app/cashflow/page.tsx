"use client";
// Phase 4 — interactive forecasting dashboard. Every number comes from GET /intel/forecast (computed in Python with
// Decimal); this page only arranges it. Values are converted to OMR floats for chart geometry only.
import * as React from "react";
import { Area, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { AlertTriangle, CalendarRange, CheckCircle2, FlaskConical, Info, ShieldAlert } from "lucide-react";
import { Alert } from "@/components/ui/alert";
import { GateNotice, isGate } from "@/components/p5/upgrade";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Chip, Skeleton } from "@/components/ui/misc";
import { Money } from "@/components/ui/money";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { Kpi, useErrorText } from "@/components/finance/ui";
import { compact, monthLabel, ViewToggle } from "@/components/finance/charts";
import { formatBaisa } from "@/lib/money";
import { HORIZONS, useForecast, type Evaluation, type Forecast, type FPoint, type SeriesFc } from "@/lib/intel";
import { cn } from "@/lib/utils";
import { useIntelT } from "@/messages/intel";

type Metric = "revenue" | "expenses" | "profit" | "cash";
const METRICS: Metric[] = ["revenue", "expenses", "profit", "cash"];
const omr = (b: number) => b / 1000;

export default function CashflowPage() {
  const { t, fmt, locale } = useIntelT();
  const errText = useErrorText();
  const [horizon, setHorizon] = React.useState<number>(6);
  const [metric, setMetric] = React.useState<Metric>("revenue");
  const q = useForecast(horizon);
  const d = q.data;

  return (
    <div className="space-y-4" data-testid="forecast-page">
      <header className="space-y-1">
        <h1 className="text-2xl font-bold text-brand">{t.fc.title}</h1>
        <p className="max-w-3xl text-sm text-muted">{t.fc.subtitle}</p>
        {d?.is_demo && <Badge variant="gold" data-testid="demo-label"><FlaskConical />{t.demo}</Badge>}
      </header>

      <div className="flex flex-wrap items-center gap-2" role="group" aria-label={t.fc.horizon}>
        <span className="me-1 flex items-center gap-1.5 text-sm text-muted"><CalendarRange className="size-4" />{t.fc.horizon}</span>
        {HORIZONS.map((h, i) => {
          const max = d?.max_horizon ?? 12;
          const enabled = i === 0 || HORIZONS[i - 1] < max;
          return (
            <Chip key={h} selected={horizon === h} disabled={!enabled} onClick={() => setHorizon(h)} data-testid={`horizon-${h}`}
              title={enabled ? undefined : fmt(t.fc.horizonCapped, { n: h * 2, m: d?.months_used ?? 0 })}
              className="min-h-9 px-3 disabled:cursor-not-allowed disabled:opacity-40">
              {fmt(t.months, { n: h })}
            </Chip>
          );
        })}
        {d && d.revenue.horizon_capped && d.sufficiency !== "insufficient" && (
          <span className="text-xs text-muted" data-testid="horizon-capped">{fmt(t.fc.horizonShown, { h: d.revenue.horizon, r: horizon, n: horizon * 2, m: d.months_used })}</span>
        )}
      </div>

      {q.isError && (isGate(q.error) ? <GateNotice error={q.error} /> : <Alert variant="danger">{errText(q.error)}</Alert>)}
      {!d ? (q.isError ? null : <Skeleton className="h-96" />) : <Body d={d} metric={metric} setMetric={setMetric} />}
      {d && <p className="text-xs text-muted">{fmt(t.fc.asOf, { d: d.as_of })} · {locale === "ar" ? "توقيت مسقط" : "Muscat time"}</p>}
    </div>
  );
}

function Body({ d, metric, setMetric }: { d: Forecast; metric: Metric; setMetric: (m: Metric) => void }) {
  const { t, fmt, locale } = useIntelT();
  const suff = (
    <Alert variant={d.sufficiency === "insufficient" ? "warning" : d.sufficiency === "limited" ? "warning" : "info"} data-testid={`sufficiency-${d.sufficiency}`}>
      {fmt(t.fc.suff[d.sufficiency], { n: d.months_used, min: d.thresholds.min_months, b: d.thresholds.backtest_min_months })}
    </Alert>
  );
  if (d.sufficiency === "insufficient") {
    return (
      <div className="space-y-4">
        {suff}
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          <Kpi label={t.fc.kpi.cashNow} baisa={d.cash_balance_baisa} tone="brand" />
        </div>
        <Limitations d={d} />
      </div>
    );
  }
  const first = d.revenue.points[0];
  const lastCash = d.cash.path[d.cash.path.length - 1];
  return (
    <div className="space-y-4">
      {suff}
      <div className="grid grid-cols-1 gap-3 min-[480px]:grid-cols-2 lg:grid-cols-4 [&>*]:min-w-0" data-testid="forecast-kpis">
        <Kpi label={t.fc.kpi.cashNow} baisa={d.cash_balance_baisa} tone="brand" />
        <Kpi label={fmt(t.fc.kpi.nextRevenue, { m: monthLabel(first.month, locale) })} baisa={first.value}
          hint={`${formatBaisa(first.low, locale)} – ${formatBaisa(first.high, locale)}`} />
        <Kpi label={fmt(t.fc.kpi.nextProfit, { m: monthLabel(d.profit.points[0].month, locale) })} baisa={d.profit.points[0].value}
          hint={`${formatBaisa(d.profit.points[0].low, locale)} – ${formatBaisa(d.profit.points[0].high, locale)}`} />
        <Kpi label={fmt(t.fc.kpi.endCash, { m: monthLabel(lastCash.month, locale) })} baisa={lastCash.balance}
          hint={`${formatBaisa(lastCash.pessimistic, locale)} – ${formatBaisa(lastCash.optimistic, locale)}`} />
      </div>

      <Card>
        <CardHeader className="gap-3">
          <div className="flex flex-wrap gap-1.5" role="tablist" aria-label={t.fc.title}>
            {METRICS.map((m) => (
              <button key={m} type="button" role="tab" aria-selected={metric === m} onClick={() => setMetric(m)} data-testid={`metric-${m}`}
                className={cn("rounded-full px-3.5 py-1.5 text-sm transition-colors",
                  metric === m ? "bg-primary text-primary-fg" : "bg-muted-bg text-muted hover:text-foreground")}>
                {t.fc.metrics[m]}
              </button>
            ))}
          </div>
        </CardHeader>
        <CardContent>
          <ForecastChart d={d} metric={metric} />
          <p className="mt-3 flex items-start gap-1.5 text-xs text-muted" data-testid="mtd-note">
            <Info className="mt-0.5 size-3.5 shrink-0" />
            {fmt(t.fc.mtdNote, {
              m: monthLabel(d.current_month.month, locale),
              v: formatBaisa(metric === "cash" ? d.current_month.net_cash_baisa : metric === "profit" ? d.current_month.net_profit_baisa
                : metric === "expenses" ? d.current_month.expenses_baisa : d.current_month.revenue_baisa, locale),
            })}
          </p>
        </CardContent>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2 [&>*]:min-w-0">
        <EvaluationPanel d={d} metric={metric} />
        <CashPanel d={d} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2 [&>*]:min-w-0">
        <Seasonality d={d} />
        <Products d={d} />
      </div>
      <Limitations d={d} />
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ chart
type Row = { month: string; label: string; actual?: number; fc?: number; band?: [number, number]; actualB?: number; fcB?: FPoint };

function useRows(d: Forecast, metric: Metric): Row[] {
  const { locale } = useIntelT();
  return React.useMemo(() => {
    const hist = d.history;
    let actual: number[];
    if (metric === "cash") {
      // Month-end balances derived backward from today's balance (exact integer arithmetic on ledger values).
      const ends: number[] = new Array(hist.length);
      let end = d.cash_balance_baisa - d.current_month.net_cash_baisa;
      for (let i = hist.length - 1; i >= 0; i--) { ends[i] = end; end -= hist[i].net_cash_baisa; }
      actual = ends;
    } else {
      const key = metric === "revenue" ? "revenue_baisa" : metric === "expenses" ? "expenses_baisa" : "net_profit_baisa";
      actual = hist.map((m) => m[key]);
    }
    const pts: FPoint[] = metric === "cash"
      ? d.cash.path.map((p) => ({ month: p.month, value: p.balance, low: p.pessimistic, high: p.optimistic }))
      : (metric === "profit" ? d.profit.points : d[metric].points);
    const rows: Row[] = hist.map((m, i) => ({ month: m.month, label: monthLabel(m.month, locale), actual: omr(actual[i]), actualB: actual[i] }));
    if (rows.length && pts.length) {
      // Connect the dashed forecast to the last actual point (no interval there).
      const last = rows[rows.length - 1];
      last.fc = last.actual;
      last.band = [last.actual!, last.actual!];
    }
    for (const p of pts) {
      rows.push({ month: p.month, label: monthLabel(p.month, locale), fc: omr(p.value), band: [omr(p.low), omr(p.high)], fcB: p });
    }
    return rows;
  }, [d, metric, locale]);
}

function ForecastChart({ d, metric }: { d: Forecast; metric: Metric }) {
  const { t, fmt, locale } = useIntelT();
  const [table, setTable] = React.useState(false);
  const rows = useRows(d, metric);
  const color = metric === "expenses" ? "var(--chart-out)" : "var(--chart-in)";
  const horizon = rows.filter((r) => r.fcB).length;
  const label = fmt(t.fc.chartLabel, { metric: t.fc.metrics[metric], n: d.history.length, h: horizon });
  return (
    <div data-testid="forecast-chart">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted" aria-hidden>
          <li className="flex items-center gap-1.5"><span className="h-0.5 w-5 rounded" style={{ background: color }} />{t.fc.legend.actual}</li>
          <li className="flex items-center gap-1.5"><span className="w-5 border-t-2 border-dashed" style={{ borderColor: color }} />{t.fc.legend.forecast}</li>
          <li className="flex items-center gap-1.5"><span className="h-2.5 w-5 rounded-sm opacity-25" style={{ background: color }} />{t.fc.legend.band}</li>
        </ul>
        <ViewToggle table={table} setTable={setTable} />
      </div>
      {table ? (
        <div className="max-h-80 overflow-auto" data-testid="forecast-table">
          <Table>
            <THead><TR><TH>{t.fc.table.month}</TH><TH>{t.fc.table.actual}</TH><TH>{t.fc.table.forecast}</TH><TH>{t.fc.table.low}</TH><TH>{t.fc.table.high}</TH></TR></THead>
            <TBody>
              {rows.map((r) => (
                <TR key={r.month}>
                  <TD><bdi className="tabular">{r.month}</bdi></TD>
                  <TD>{r.actualB !== undefined ? <Money baisa={r.actualB} /> : "—"}</TD>
                  <TD>{r.fcB ? <Money baisa={r.fcB.value} className="font-semibold" /> : "—"}</TD>
                  <TD>{r.fcB ? <Money baisa={r.fcB.low} /> : "—"}</TD>
                  <TD>{r.fcB ? <Money baisa={r.fcB.high} /> : "—"}</TD>
                </TR>
              ))}
            </TBody>
          </Table>
        </div>
      ) : (
        <div className="h-72" role="img" aria-label={label}>
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={rows} margin={{ top: 8, right: 8, left: 8, bottom: 0 }}>
              <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
              <XAxis dataKey="label" reversed={locale === "ar"} tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: "var(--muted)" }} interval="preserveStartEnd" minTickGap={16} />
              <YAxis orientation={locale === "ar" ? "right" : "left"} tickLine={false} axisLine={false} width={48}
                tick={{ fontSize: 11, fill: "var(--muted)" }} tickFormatter={(v) => compact(v, locale)} />
              <Tooltip cursor={{ stroke: "var(--muted)", strokeDasharray: "3 3" }} content={({ active, payload }) => {
                const p = active && (payload?.[0]?.payload as Row | undefined);
                if (!p) return null;
                return (
                  <div className="rounded-xl border border-border bg-card px-3 py-2 text-xs shadow-lg">
                    <p className="mb-1 font-semibold"><bdi className="tabular">{p.month}</bdi></p>
                    {p.actualB !== undefined && <p className="flex justify-between gap-4"><span className="text-muted">{t.fc.legend.actual}</span><Money baisa={p.actualB} className="font-medium" /></p>}
                    {p.fcB && <>
                      <p className="flex justify-between gap-4"><span className="text-muted">{t.fc.legend.forecast}</span><Money baisa={p.fcB.value} className="font-medium" /></p>
                      <p className="flex justify-between gap-4"><span className="text-muted">{t.fc.legend.band}</span>
                        <span><Money baisa={p.fcB.low} /> – <Money baisa={p.fcB.high} /></span></p>
                    </>}
                  </div>
                );
              }} />
              <Area dataKey="band" stroke="none" fill={color} fillOpacity={0.16} isAnimationActive={false} connectNulls={false} activeDot={false} />
              <Line type="monotone" dataKey="actual" stroke={color} strokeWidth={2} dot={{ r: 3 }} activeDot={{ r: 5, stroke: "var(--card)", strokeWidth: 2 }} connectNulls={false} animationDuration={500} />
              <Line type="monotone" dataKey="fc" stroke={color} strokeWidth={2} strokeDasharray="6 4" dot={{ r: 3, strokeDasharray: "" }} activeDot={{ r: 5 }} connectNulls={false} animationDuration={500} />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ evaluation
function EvalRows({ label, s }: { label?: string; s: SeriesFc }) {
  const { t, fmt } = useIntelT();
  const e: Evaluation | null = s.evaluation;
  return (
    <div className="space-y-1.5" data-testid="eval-rows">
      {label && <p className="text-xs font-semibold text-muted">{label}</p>}
      <KV k={t.fc.eval.method}><Badge variant="brand">{s.method ? t.fc.methods[s.method] ?? s.method : "—"}</Badge></KV>
      {e ? <>
        <KV k={t.fc.eval.points}><bdi className="tabular">{e.backtest_points}</bdi></KV>
        <KV k={t.fc.eval.mae}><Money baisa={e.mae_baisa} /></KV>
        <KV k={t.fc.eval.wape}><bdi dir="ltr" className="tabular">{e.wape_pct ?? "—"}%</bdi></KV>
        <KV k={t.fc.eval.skill}><bdi dir="ltr" className="tabular">{e.skill_vs_naive_pct ?? "—"}%</bdi></KV>
        {s.candidates && s.candidates.length > 1 && (
          <div className="pt-1">
            <p className="mb-1 text-xs text-muted">{t.fc.eval.candidates}</p>
            <ul className="space-y-0.5 text-xs">
              {s.candidates.map((c) => (
                <li key={c.method} className={cn("flex justify-between gap-3 rounded px-2 py-0.5", c.method === s.method && "bg-mint/70 font-semibold")}>
                  <span>{t.fc.methods[c.method] ?? c.method}</span>
                  <span className="tabular"><Money baisa={c.mae_baisa} /> · <bdi dir="ltr">{c.wape_pct ?? "—"}%</bdi></span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </> : <p className="text-xs text-warning">{fmt(t.fc.eval.none, { b: 6 })}</p>}
      {s.interval_basis && <p className="text-xs text-muted">{t.fc.eval.basis[s.interval_basis] ?? s.interval_basis}</p>}
    </div>
  );
}

function KV({ k, children }: { k: string; children: React.ReactNode }) {
  return <div className="flex items-center justify-between gap-3 text-sm"><span className="text-muted">{k}</span><span className="text-end">{children}</span></div>;
}

function EvaluationPanel({ d, metric }: { d: Forecast; metric: Metric }) {
  const { t } = useIntelT();
  const anyEval = metric === "revenue" ? d.revenue.evaluation : metric === "expenses" ? d.expenses.evaluation : d.cash_in.evaluation;
  return (
    <Card data-testid="evaluation-panel">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base"><CheckCircle2 className="size-4 text-primary" />{t.fc.eval.title} — {t.fc.metrics[metric]}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        {metric === "revenue" && <EvalRows s={d.revenue} />}
        {metric === "expenses" && <EvalRows s={d.expenses} />}
        {metric === "profit" && <>
          <p className="text-xs text-muted">{t.fc.eval.profitNote}</p>
          <EvalRows label={t.fc.metrics.revenue} s={d.revenue} />
          <EvalRows label={t.fc.metrics.expenses} s={d.expenses} />
        </>}
        {metric === "cash" && <>
          <p className="text-xs text-muted">{t.fc.eval.cashNote}</p>
          <EvalRows label={t.rec.ev.cash_in_baisa} s={d.cash_in} />
          <EvalRows label={t.rec.ev.cash_out_baisa} s={d.cash_out} />
        </>}
        {anyEval?.selection_bias_note && <p className="rounded-lg bg-muted-bg/70 px-3 py-2 text-xs text-muted">{t.fc.eval.bias}</p>}
      </CardContent>
    </Card>
  );
}

// ------------------------------------------------------------------------------------------------ cash
function CashPanel({ d }: { d: Forecast }) {
  const { t, fmt, locale } = useIntelT();
  const c = d.cash;
  const at = c.path.find((p) => p.month === c.shortfall_month);
  return (
    <Card data-testid="cash-panel">
      <CardHeader><CardTitle className="flex items-center gap-2 text-base"><ShieldAlert className="size-4 text-primary" />{t.fc.cash.title}</CardTitle></CardHeader>
      <CardContent className="space-y-3">
        {c.shortfall === "none" && <Alert variant="success" data-testid="shortfall-none">{t.fc.cash.none}</Alert>}
        {c.shortfall !== "none" && at && (
          <Alert variant={c.shortfall === "likely" ? "danger" : "warning"} data-testid={`shortfall-${c.shortfall}`}>
            {fmt(t.fc.cash[c.shortfall], { m: monthLabel(at.month, locale), v: formatBaisa(c.shortfall === "likely" ? at.balance : at.pessimistic, locale) })}
          </Alert>
        )}
        <div className="grid grid-cols-2 gap-2">
          <div className="rounded-xl bg-muted-bg/60 px-3 py-2"><p className="text-xs text-muted">{t.fc.cash.need}</p>
            <p className="font-display font-bold text-brand"><Money baisa={c.funding_need_baisa} /></p></div>
          <div className="rounded-xl bg-muted-bg/60 px-3 py-2"><p className="text-xs text-muted">{t.fc.cash.needCautious}</p>
            <p className="font-display font-bold text-brand"><Money baisa={c.funding_need_pessimistic_baisa} /></p></div>
        </div>
        <Table>
          <THead><TR><TH>{t.fc.table.month}</TH><TH>{t.fc.cash.base}</TH><TH>{t.fc.cash.cautious}</TH></TR></THead>
          <TBody>
            {c.path.map((p) => (
              <TR key={p.month}>
                <TD><bdi className="tabular">{p.month}</bdi></TD>
                <TD><Money baisa={p.balance} className={cn(p.balance < c.threshold_baisa && "text-danger font-semibold")} /></TD>
                <TD><Money baisa={p.pessimistic} className={cn(p.pessimistic < c.threshold_baisa && "text-warning font-semibold")} /></TD>
              </TR>
            ))}
          </TBody>
        </Table>
        <p className="text-xs text-muted">{fmt(t.fc.cash.threshold, { v: formatBaisa(c.threshold_baisa, locale) })} · {t.fc.cash.ownerNote}</p>
      </CardContent>
    </Card>
  );
}

// ------------------------------------------------------------------------------------------------ seasonality / products
function Seasonality({ d }: { d: Forecast }) {
  const { t, fmt, locale } = useIntelT();
  const s = d.seasonality;
  const name = (m: number) => new Intl.DateTimeFormat(locale === "ar" ? "ar-OM-u-nu-latn" : "en", { month: "long", timeZone: "UTC" }).format(new Date(Date.UTC(2024, m - 1, 1)));
  return (
    <Card data-testid="seasonality-panel">
      <CardHeader><CardTitle className="text-base">{t.fc.season.title}</CardTitle></CardHeader>
      <CardContent className="space-y-2 text-sm">
        {s.status === "insufficient" || s.status === "none" ? (
          <p className="text-muted" data-testid="season-insufficient">{fmt(t.fc.season.insufficient, { n: s.months_used })}</p>
        ) : (
          <>
            <Badge variant={s.status === "confirmed" ? "success" : "warning"}>
              {s.status === "confirmed" ? fmt(t.fc.season.confirmed, { y: s.years ?? 2 }) : t.fc.season.observed_once}
            </Badge>
            <KV k={t.fc.season.peak}>{s.peak_months?.length ? s.peak_months.map(name).join("، ") : t.fc.season.nonePeak}</KV>
            <KV k={t.fc.season.low}>{s.low_months?.length ? s.low_months.map(name).join("، ") : t.fc.season.nonePeak}</KV>
          </>
        )}
        <p className="text-xs text-muted">{fmt(t.fc.ml, { min: d.ml_evaluation.min_months, n: d.ml_evaluation.months_available })}</p>
      </CardContent>
    </Card>
  );
}

function Products({ d }: { d: Forecast }) {
  const { t, fmt, locale } = useIntelT();
  const next = d.products[0]?.points[0]?.month;
  return (
    <Card data-testid="product-demand">
      <CardHeader>
        <CardTitle className="text-base">{t.fc.products.title}</CardTitle>
        {next && <CardDescription>{fmt(t.fc.products.next, { m: monthLabel(next, locale) })}</CardDescription>}
      </CardHeader>
      <CardContent>
        {d.products.length === 0 ? <p className="text-sm text-muted">{t.fc.products.empty}</p> : (
          <Table>
            <THead><TR><TH>{t.fc.products.product}</TH><TH>{t.fc.table.forecast}</TH><TH>{t.fc.products.range}</TH><TH>{t.fc.products.wape}</TH></TR></THead>
            <TBody>
              {d.products.map((p) => {
                const pt = p.points[0];
                return (
                  <TR key={p.product_id}>
                    <TD className="max-w-40 truncate" title={`${t.fc.products.method}: ${p.method ? t.fc.methods[p.method] ?? p.method : "—"}`}>{p.name}</TD>
                    <TD><bdi className="tabular font-semibold">{pt ? trimQty(pt.qty) : "—"}</bdi></TD>
                    <TD><bdi className="tabular text-muted" dir="ltr">{pt ? `${trimQty(pt.low)}–${trimQty(pt.high)}` : "—"}</bdi></TD>
                    <TD><bdi className="tabular" dir="ltr">{p.evaluation?.wape_pct != null ? `${p.evaluation.wape_pct}%` : "—"}</bdi></TD>
                  </TR>
                );
              })}
            </TBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}
/** Quantities arrive as decimal strings; drop trailing zeros for display only. */
const trimQty = (s: string) => (s.includes(".") ? s.replace(/\.?0+$/, "") : s);

function Limitations({ d }: { d: Forecast }) {
  const { t } = useIntelT();
  return (
    <Card data-testid="limitations">
      <CardHeader><CardTitle className="flex items-center gap-2 text-base"><AlertTriangle className="size-4 text-warning" />{t.fc.limits.title}</CardTitle></CardHeader>
      <CardContent>
        <ul className="list-disc space-y-1 ps-5 text-sm text-muted">
          {d.limitations.map((l) => <li key={l}>{t.fc.limits[l] ?? l}</li>)}
        </ul>
      </CardContent>
    </Card>
  );
}
