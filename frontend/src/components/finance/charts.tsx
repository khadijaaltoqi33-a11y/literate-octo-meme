"use client";
// Charts render values returned by the API (integer baisa). Converting to OMR numbers here is for axis/geometry
// only; every number shown as text goes through formatBaisa (exact integer formatting).
import * as React from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { Money } from "@/components/ui/money";
import { formatBaisa } from "@/lib/money";
import type { Dashboard } from "@/lib/finance";
import { useF } from "@/messages/finance";
import { Growth } from "@/components/finance/ui";

const omr = (b: number) => b / 1000;
export const compact = (v: number, locale: string) =>
  new Intl.NumberFormat(locale === "ar" ? "ar-OM-u-nu-latn" : "en", { notation: "compact", maximumFractionDigits: 1 }).format(v);

export function monthLabel(ym: string, locale: string) {
  const [y, m] = ym.split("-").map(Number);
  return new Intl.DateTimeFormat(locale === "ar" ? "ar-OM-u-nu-latn" : "en", { month: "short", timeZone: "UTC" })
    .format(new Date(Date.UTC(y, m - 1, 1))) + (m === 1 ? ` ${y}` : "");
}
function dayLabel(d: string, locale: string, bucket: "day" | "month") {
  if (bucket === "month") return monthLabel(d.slice(0, 7), locale);
  const [, m, day] = d.split("-").map(Number);
  return `${day}/${m}`;
}

export function Legend({ items }: { items: { color: string; label: string }[] }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted" aria-hidden>
      {items.map((i) => (
        <li key={i.label} className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: i.color }} />{i.label}</li>
      ))}
    </ul>
  );
}

export function TipBox({ title, rows }: { title: string; rows: { label: string; baisa: number; color?: string }[] }) {
  return (
    <div className="rounded-xl border border-border bg-card px-3 py-2 text-xs shadow-lg">
      <p className="mb-1 font-semibold">{title}</p>
      {rows.map((r) => (
        <p key={r.label} className="flex items-center justify-between gap-4">
          <span className="flex items-center gap-1.5 text-muted">{r.color && <span className="size-2 rounded-sm" style={{ background: r.color }} />}{r.label}</span>
          <Money baisa={r.baisa} className="font-medium" />
        </p>
      ))}
    </div>
  );
}

export function ViewToggle({ table, setTable }: { table: boolean; setTable: (v: boolean) => void }) {
  const { f } = useF();
  return (
    <button type="button" onClick={() => setTable(!table)} className="text-xs text-primary underline-offset-4 hover:underline">
      {table ? f.dash.chart : f.dash.table}
    </button>
  );
}

export function MonthlyChart({ data }: { data: Dashboard["monthly"] }) {
  const { f, locale } = useF();
  const [table, setTable] = React.useState(false);
  const rows = data.map((m) => ({ ...m, label: monthLabel(m.month, locale), rev: omr(m.revenue_baisa), exp: omr(m.expenses_baisa) }));
  return (
    <div>
      <div className="mb-2 flex items-center justify-between gap-2">
        <Legend items={[{ color: "var(--chart-in)", label: f.dash.revenue }, { color: "var(--chart-out)", label: f.dash.expensesAll }]} />
        <ViewToggle table={table} setTable={setTable} />
      </div>
      {table ? (
        <Table>
          <THead><TR><TH>{f.dash.month}</TH><TH>{f.dash.revenue}</TH><TH>{f.dash.expensesAll}</TH><TH>{f.dash.netProfit}</TH><TH>{f.dash.growth}</TH></TR></THead>
          <TBody>{data.map((m) => (
            <TR key={m.month}><TD>{m.month}</TD><TD><Money baisa={m.revenue_baisa} /></TD><TD><Money baisa={m.expenses_baisa} /></TD>
              <TD><Money baisa={m.net_profit_baisa} /></TD><TD><Growth pct={m.growth_pct} /></TD></TR>
          ))}</TBody>
        </Table>
      ) : (
        <div className="h-64" role="img" aria-label={f.dash.monthly}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={rows} barGap={2} barCategoryGap="22%" margin={{ top: 8, right: 4, left: 4, bottom: 0 }}>
              <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
              <XAxis dataKey="label" reversed={locale === "ar"} tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: "var(--muted)" }} interval="preserveStartEnd" />
              <YAxis orientation={locale === "ar" ? "right" : "left"} tickLine={false} axisLine={false} width={44}
                tick={{ fontSize: 11, fill: "var(--muted)" }} tickFormatter={(v) => compact(v, locale)} />
              <Tooltip cursor={{ fill: "var(--muted-bg)", opacity: 0.6 }} content={({ active, payload }) => {
                const p = active && payload?.[0]?.payload as (typeof rows)[number] | undefined;
                if (!p) return null;
                return <TipBox title={p.month} rows={[
                  { label: f.dash.revenue, baisa: p.revenue_baisa, color: "var(--chart-in)" },
                  { label: f.dash.expensesAll, baisa: p.expenses_baisa, color: "var(--chart-out)" },
                  { label: f.dash.netProfit, baisa: p.net_profit_baisa },
                ]} />;
              }} />
              <Bar dataKey="rev" name={f.dash.revenue} fill="var(--chart-in)" radius={[4, 4, 0, 0]} maxBarSize={18} animationDuration={500} />
              <Bar dataKey="exp" name={f.dash.expensesAll} fill="var(--chart-out)" radius={[4, 4, 0, 0]} maxBarSize={18} animationDuration={500} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}

export function CashTrendChart({ data, bucket }: { data: Dashboard["trend"]; bucket: "day" | "month" }) {
  const { f, locale } = useF();
  const [table, setTable] = React.useState(false);
  const rows = data.map((d) => ({ ...d, label: dayLabel(d.bucket, locale, bucket), bal: omr(d.balance_baisa) }));
  if (!rows.length) return <p className="py-10 text-center text-sm text-muted">{f.dash.noData}</p>;
  return (
    <div>
      <div className="mb-2 flex justify-end"><ViewToggle table={table} setTable={setTable} /></div>
      {table ? (
        <div className="max-h-64 overflow-auto">
          <Table>
            <THead><TR><TH>{f.common.date}</TH><TH>{f.dash.in}</TH><TH>{f.dash.out}</TH><TH>{f.dash.balance}</TH></TR></THead>
            <TBody>{data.map((d) => (
              <TR key={d.bucket}><TD>{d.bucket}</TD><TD><Money baisa={d.cash_in_baisa} /></TD><TD><Money baisa={d.cash_out_baisa} /></TD><TD><Money baisa={d.balance_baisa} /></TD></TR>
            ))}</TBody>
          </Table>
        </div>
      ) : (
        <div className="h-64" role="img" aria-label={`${f.dash.cashTrend}: ${formatBaisa(data[data.length - 1].balance_baisa, locale)}`}>
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={rows} margin={{ top: 8, right: 8, left: 8, bottom: 0 }}>
              <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
              <XAxis dataKey="label" reversed={locale === "ar"} tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: "var(--muted)" }} minTickGap={24} />
              <YAxis orientation={locale === "ar" ? "right" : "left"} tickLine={false} axisLine={false} width={44}
                tick={{ fontSize: 11, fill: "var(--muted)" }} tickFormatter={(v) => compact(v, locale)} />
              <Tooltip cursor={{ stroke: "var(--muted)", strokeDasharray: "3 3" }} content={({ active, payload }) => {
                const p = active && payload?.[0]?.payload as (typeof rows)[number] | undefined;
                if (!p) return null;
                return <TipBox title={p.bucket} rows={[
                  { label: f.dash.balance, baisa: p.balance_baisa, color: "var(--chart-in)" },
                  { label: f.dash.in, baisa: p.cash_in_baisa }, { label: f.dash.out, baisa: p.cash_out_baisa },
                ]} />;
              }} />
              <Line animationDuration={500} type="monotone" dataKey="bal" stroke="var(--chart-in)" strokeWidth={2} dot={rows.length < 20 ? { r: 3 } : false}
                activeDot={{ r: 5, stroke: "var(--card)", strokeWidth: 2 }} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}
