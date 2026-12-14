"use client";
// Renders a passport snapshot (owner copy, consent preview or financier copy). Every number comes from the
// server-computed snapshot (integer baisa / fixed-decimal strings); nothing is recalculated here.
import * as React from "react";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { AlertTriangle, EyeOff, FileWarning, HeartPulse, Scale } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Money } from "@/components/ui/money";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { compact, Legend, monthLabel, TipBox, ViewToggle } from "@/components/finance/charts";
import { SECTIONS, type SectionKey, type Snapshot } from "@/lib/portals";
import { cn } from "@/lib/utils";
import { useP5 } from "@/messages/p5";
import { useIntelT } from "@/messages/intel";

const omr = (b: number) => b / 1000;
const IN = "var(--chart-in)", OUT = "var(--chart-out)";

export function DataBasisNotice({ className }: { className?: string }) {
  const { t } = useP5();
  return (
    <div data-testid="data-basis" className={cn("flex items-start gap-3 rounded-2xl border border-warning/40 bg-warning-bg px-4 py-3 text-sm", className)}>
      <FileWarning className="mt-0.5 size-5 shrink-0 text-warning" />
      <div><p className="font-semibold text-warning">{t.pp.basisTitle}: {t.common.notAudited}</p><p className="mt-0.5 text-muted">{t.pp.basis}</p></div>
    </div>
  );
}

function Stat({ label, children, tone }: { label: string; children: React.ReactNode; tone?: "bad" }) {
  return (
    <div className="rounded-xl bg-muted-bg/60 px-3 py-2.5">
      <p className="text-xs text-muted">{label}</p>
      <p className={cn("mt-0.5 font-display font-semibold", tone === "bad" ? "text-danger" : "text-brand")}>{children}</p>
    </div>
  );
}
const Pct = ({ v }: { v: string | null | undefined }) => (v == null ? <span className="text-muted">—</span> : <bdi dir="ltr" className="tabular">{v}%</bdi>);

function Section({ k, children }: { k: SectionKey; children: React.ReactNode }) {
  const { t } = useP5();
  return (
    <Card data-testid={`pp-section-${k}`} className="break-inside-avoid">
      <CardHeader className="pb-2"><CardTitle className="text-base">{t.sections[k]}</CardTitle></CardHeader>
      <CardContent className="space-y-3">{children}</CardContent>
    </Card>
  );
}

function NotShared({ k }: { k: SectionKey }) {
  const { t } = useP5();
  return (
    <div data-testid={`pp-notshared-${k}`} className="flex items-center gap-2 rounded-2xl border border-dashed border-border px-4 py-3 text-sm text-muted">
      <EyeOff className="size-4" /><span className="font-medium">{t.sections[k]}</span> — {t.fin.notShared}
    </div>
  );
}

type MonthRow = { month: string; a: number; b?: number };
function MonthlyBars({ rows, aLabel, bLabel, label, signed }: { rows: MonthRow[]; aLabel: string; bLabel?: string; label: string; signed?: boolean }) {
  const { locale } = useP5();
  const [table, setTable] = React.useState(false);
  const data = rows.map((r) => ({ ...r, label: monthLabel(r.month, locale), av: omr(r.a), bv: r.b === undefined ? undefined : omr(r.b) }));
  return (
    <div>
      <div className="mb-2 flex items-center justify-between gap-2">
        {bLabel ? <Legend items={[{ color: IN, label: aLabel }, { color: OUT, label: bLabel }]} /> : <span />}
        <ViewToggle table={table} setTable={setTable} />
      </div>
      {table ? (
        <Table>
          <THead><TR><TH>{locale === "ar" ? "الشهر" : "Month"}</TH><TH>{aLabel}</TH>{bLabel && <TH>{bLabel}</TH>}</TR></THead>
          <TBody>{rows.map((r) => <TR key={r.month}><TD>{r.month}</TD><TD><Money baisa={r.a} /></TD>{bLabel && <TD><Money baisa={r.b ?? 0} /></TD>}</TR>)}</TBody>
        </Table>
      ) : (
        <div className="h-56" role="img" aria-label={label}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} barGap={2} barCategoryGap="22%" margin={{ top: 8, right: 4, left: 4, bottom: 0 }}>
              <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
              <XAxis dataKey="label" reversed={locale === "ar"} tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: "var(--muted)" }} interval="preserveStartEnd" />
              <YAxis orientation={locale === "ar" ? "right" : "left"} tickLine={false} axisLine={false} width={44}
                tick={{ fontSize: 11, fill: "var(--muted)" }} tickFormatter={(v) => compact(v, locale)} />
              <Tooltip cursor={{ fill: "var(--muted-bg)", opacity: 0.6 }} content={({ active, payload }) => {
                const p = active && (payload?.[0]?.payload as (typeof data)[number] | undefined);
                if (!p) return null;
                return <TipBox title={p.month} rows={[{ label: aLabel, baisa: p.a, color: signed ? undefined : IN },
                  ...(bLabel ? [{ label: bLabel, baisa: p.b ?? 0, color: OUT }] : [])]} />;
              }} />
              <Bar dataKey="av" fill={IN} radius={[4, 4, 0, 0]} maxBarSize={18} animationDuration={400}>
                {signed && data.map((d) => <Cell key={d.month} fill={d.a < 0 ? OUT : IN} />)}
              </Bar>
              {bLabel && <Bar dataKey="bv" fill={OUT} radius={[4, 4, 0, 0]} maxBarSize={18} animationDuration={400} />}
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}

function HealthBlock({ h }: { h: NonNullable<Snapshot["sections"]["health"]> }) {
  const { t, fmt, locale } = useP5();
  const it = useIntelT().t;
  const tone = (s: number | null) => (s === null ? "bg-muted" : s >= 75 ? "bg-success" : s >= 50 ? "bg-warning" : "bg-danger");
  return (
    <div className="space-y-3">
      {h.status === "insufficient" ? (
        <div className="flex items-start gap-2 rounded-xl bg-warning-bg px-3 py-2 text-sm text-warning">
          <AlertTriangle className="mt-0.5 size-4 shrink-0" />
          <div>{it.hl.insufficient}<ul className="list-disc ps-5">{h.reasons.map((r) => <li key={r}>{it.hl.reasons[r] ?? r}</li>)}</ul></div>
        </div>
      ) : (
        <div className="flex items-center gap-4">
          <div className="grid size-20 place-items-center rounded-full border-4 border-primary/25 font-display text-2xl font-bold text-brand" data-testid="pp-health-score">{h.score}</div>
          <div>
            <p className="text-sm text-muted">{t.pp.health.score} · {fmt(t.pp.health.asOf, { m: monthLabel(h.as_of_month, locale) })}</p>
            {h.band && <Badge variant={h.band === "strong" ? "success" : h.band === "fair" ? "warning" : "danger"} className="mt-1">{it.hl.band[h.band] ?? h.band}</Badge>}
          </div>
        </div>
      )}
      <ul className="space-y-2">
        {h.components.map((c) => (
          <li key={c.code} className="grid grid-cols-[minmax(0,10rem)_1fr_2.5rem] items-center gap-3 text-sm">
            <span className="truncate text-muted">{it.hl.comp[c.code] ?? c.code}</span>
            <span className="h-2 overflow-hidden rounded-full bg-muted-bg">
              <span className={cn("block h-full rounded-full", tone(c.score))} style={{ width: `${c.available ? c.score ?? 0 : 0}%` }} />
            </span>
            <span className="text-end tabular text-xs">{c.available ? c.score : "—"}</span>
          </li>
        ))}
      </ul>
      <p className="flex items-center gap-2 text-xs text-muted"><HeartPulse className="size-3.5" />{t.pp.health.disclaimer}</p>
    </div>
  );
}

/** showNotShared: render a placeholder for sections absent from a filtered (shared) snapshot. */
export function PassportView({ snap, showNotShared = false }: { snap: Snapshot; showNotShared?: boolean }) {
  const { t, fmt, m, locale } = useP5();
  const s = snap.sections;
  const present = (k: SectionKey) => k in s;
  const revExp: MonthRow[] = (s.revenue?.monthly ?? s.expenses?.monthly ?? []).map((r, i) => ({
    month: r.month, a: s.revenue?.monthly[i]?.revenue_baisa ?? 0, b: s.expenses ? s.expenses.monthly[i]?.expenses_baisa ?? 0 : undefined,
  }));
  return (
    <div className="space-y-4" data-testid="passport-view">
      <DataBasisNotice />
      <div className="grid gap-4 lg:grid-cols-2">
        {SECTIONS.map((k) => {
          if (!present(k)) return showNotShared ? <NotShared key={k} k={k} /> : null;
          switch (k) {
            case "profile": {
              const p = s.profile!;
              return (
                <Section key={k} k={k}>
                  <p className="font-display text-lg font-bold text-brand">{p.name}</p>
                  <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
                    <dt className="text-muted">{t.pp.profile.sector}</dt><dd>{m.categories[p.sector] ?? p.sector}</dd>
                    <dt className="text-muted">{t.pp.profile.wilayat}</dt><dd>{m.wilayats[p.wilayat] ?? p.wilayat}</dd>
                    <dt className="text-muted">{t.pp.profile.payments}</dt><dd>{p.payment_methods.map((x) => m.payments[x] ?? x).join("، ")}</dd>
                    <dt className="text-muted">{t.pp.profile.recording}</dt><dd>{m.recording[p.recording_method] ?? p.recording_method}</dd>
                    <dt className="text-muted">{t.pp.profile.firstRecord}</dt><dd className="tabular">{p.first_record ?? "—"}</dd>
                    <dt className="text-muted">{t.pp.profile.since}</dt><dd className="tabular">{p.on_dafter_since}</dd>
                  </dl>
                  {p.products_description && <p className="rounded-xl bg-muted-bg/60 px-3 py-2 text-sm"><span className="text-muted">{t.pp.profile.products}: </span>{p.products_description}</p>}
                </Section>
              );
            }
            case "revenue": {
              const r = s.revenue!;
              return (
                <Section key={k} k={k}>
                  <div className="grid grid-cols-2 gap-2">
                    <Stat label={t.pp.rev.total}><Money baisa={r.total_baisa} /></Stat>
                    <Stat label={t.pp.rev.avg}><Money baisa={r.average_monthly_baisa} /></Stat>
                    <Stat label={t.pp.rev.high}>{r.highest_month ? monthLabel(r.highest_month, locale) : "—"}</Stat>
                    <Stat label={t.pp.rev.low}>{r.lowest_month ? monthLabel(r.lowest_month, locale) : "—"}</Stat>
                  </div>
                  <MonthlyBars rows={revExp} aLabel={t.pp.chart.revenue} bLabel={s.expenses ? t.pp.chart.expenses : undefined} label={t.sections.revenue} />
                </Section>
              );
            }
            case "expenses": {
              const e = s.expenses!;
              return (
                <Section key={k} k={k}>
                  <div className="grid grid-cols-2 gap-2">
                    <Stat label={t.pp.exp.total}><Money baisa={e.total_baisa} /></Stat>
                    <Stat label={t.pp.exp.avg}><Money baisa={e.average_monthly_baisa} /></Stat>
                  </div>
                  {!s.revenue && <MonthlyBars rows={e.monthly.map((x) => ({ month: x.month, a: x.expenses_baisa }))} aLabel={t.pp.chart.expenses} label={t.sections.expenses} />}
                  {e.top_categories.length > 0 && (
                    <div>
                      <p className="mb-1.5 text-xs font-medium text-muted">{t.pp.exp.top}</p>
                      <ul className="space-y-1.5">{e.top_categories.map((c) => (
                        <li key={c.name_en} className="grid grid-cols-[1fr_auto] items-center gap-2 text-sm">
                          <span className="flex items-center gap-2"><span className="h-1.5 rounded-full bg-[var(--chart-out)]" style={{ width: `${Math.max(4, Number(c.share_pct))}px` }} />{locale === "ar" ? c.name_ar : c.name_en}</span>
                          <span className="flex items-center gap-2"><Money baisa={c.total_baisa} /><span className="w-12 text-end text-xs text-muted"><Pct v={c.share_pct} /></span></span>
                        </li>
                      ))}</ul>
                    </div>
                  )}
                </Section>
              );
            }
            case "profit": {
              const p = s.profit!;
              return (
                <Section key={k} k={k}>
                  <div className="grid grid-cols-3 gap-2">
                    <Stat label={t.pp.pr.total} tone={p.total_baisa < 0 ? "bad" : undefined}><Money baisa={p.total_baisa} /></Stat>
                    <Stat label={t.pp.pr.margin}><Pct v={p.net_margin_pct} /></Stat>
                    <Stat label={t.pp.pr.profitable}>{fmt(t.pp.pr.of, { a: p.profitable_months, b: p.months })}</Stat>
                  </div>
                  <MonthlyBars rows={p.monthly.map((x) => ({ month: x.month, a: x.net_profit_baisa }))} aLabel={t.pp.chart.profit} label={t.sections.profit} signed />
                </Section>
              );
            }
            case "cash_flow": {
              const c = s.cash_flow!;
              return (
                <Section key={k} k={k}>
                  <div className="grid grid-cols-3 gap-2">
                    <Stat label={t.pp.cf.in}><Money baisa={c.total_in_baisa} /></Stat>
                    <Stat label={t.pp.cf.out}><Money baisa={c.total_out_baisa} /></Stat>
                    <Stat label={t.pp.cf.end} tone={c.cash_balance_end_baisa < 0 ? "bad" : undefined}><Money baisa={c.cash_balance_end_baisa} /></Stat>
                  </div>
                  <MonthlyBars rows={c.monthly.map((x) => ({ month: x.month, a: x.cash_in_baisa, b: x.cash_out_baisa }))} aLabel={t.pp.chart.in} bLabel={t.pp.chart.out} label={t.sections.cash_flow} />
                </Section>
              );
            }
            case "indicators": {
              const ind = s.indicators!;
              const keys = ["net_margin_pct", "gross_margin_pct", "expense_ratio_pct", "revenue_growth_pct", "revenue_volatility_cv_pct", "cash_cover_months",
                "receivables_end_baisa", "payables_end_baisa", "cash_balance_end_baisa"] as const;
              return (
                <Section key={k} k={k}>
                  <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                    {keys.map((key) => {
                      const v = ind[key];
                      return (
                        <Stat key={key} label={t.pp.ind[key]}>
                          {key.endsWith("_baisa") ? <Money baisa={v as number} /> : key === "cash_cover_months" ? (v ?? "—") : <Pct v={v as string | null} />}
                        </Stat>
                      );
                    })}
                  </div>
                </Section>
              );
            }
            case "completeness": {
              const c = s.completeness!;
              return (
                <Section key={k} k={k}>
                  <div className="grid grid-cols-2 gap-2">
                    <Stat label={t.pp.comp.score}>{c.record_completeness_score}/100</Stat>
                    <Stat label={t.pp.comp.months}>{fmt(t.pp.pr.of, { a: c.months_with_records, b: c.months_in_period })}</Stat>
                    <Stat label={t.pp.comp.txns}><span className="tabular">{c.transactions}</span></Stat>
                    <Stat label={t.pp.comp.cost}><Pct v={c.sales_with_cost_pct} /></Stat>
                  </div>
                </Section>
              );
            }
            case "health":
              return <Section key={k} k={k}><HealthBlock h={s.health!} /></Section>;
          }
        })}
      </div>
    </div>
  );
}

/** Financier-facing: DAFTER takes no financing decisions. */
export function PolicyNotice() {
  const { t } = useP5();
  return (
    <div data-testid="fin-policy" className="flex items-start gap-3 rounded-2xl border border-warning/40 bg-warning-bg px-4 py-3 text-sm">
      <Scale className="mt-0.5 size-5 shrink-0 text-warning" /><p>{t.fin.policy}</p>
    </div>
  );
}

