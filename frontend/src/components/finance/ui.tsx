"use client";
import * as React from "react";
import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Input, inputClass } from "@/components/ui/input";
import { Chip } from "@/components/ui/misc";
import { Money } from "@/components/ui/money";
import { cn } from "@/lib/utils";
import { todayMuscat, type PeriodKey, type TxnType } from "@/lib/finance";
import { useF } from "@/messages/finance";
import { ApiError } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

export const Select = React.forwardRef<HTMLSelectElement, React.SelectHTMLAttributes<HTMLSelectElement>>(
  ({ className, ...p }, ref) => <select ref={ref} className={cn(inputClass, "appearance-auto pe-2", className)} {...p} />,
);
Select.displayName = "Select";

export function useErrorText() {
  const { locale } = useI18n();
  const { f } = useF();
  const fallback = f.common.error;
  return React.useCallback((e: unknown) => (e instanceof ApiError ? e.message_for(locale) : fallback), [locale, fallback]);
}

// ---------------------------------------------------------------------------------------------- period filter
export type PeriodState = { key: PeriodKey; from: string; to: string };
export function periodQuery(p: PeriodState): string {
  return p.key === "custom" ? `period=custom&date_from=${p.from}&date_to=${p.to}` : `period=${p.key}`;
}
export function usePeriod(initial: PeriodKey = "month") {
  const today = todayMuscat();
  return React.useState<PeriodState>({ key: initial, from: today.slice(0, 8) + "01", to: today });
}

export function PeriodFilter({ value, onChange, keys = ["today", "week", "month", "quarter", "year", "custom"] }: {
  value: PeriodState; onChange: (p: PeriodState) => void; keys?: PeriodKey[];
}) {
  const { f } = useF();
  const [draft, setDraft] = React.useState({ from: value.from, to: value.to });
  return (
    <div className="flex flex-wrap items-center gap-2" role="group" aria-label={f.common.date} data-testid="period-filter">
      {keys.map((k) => (
        <Chip key={k} selected={value.key === k} className="min-h-9 px-3 text-xs" onClick={() => onChange({ ...value, key: k })}>
          {f.periods[k]}
        </Chip>
      ))}
      {value.key === "custom" && (
        <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); onChange({ key: "custom", ...draft }); }}>
          <label className="sr-only" htmlFor="pf-from">{f.common.from}</label>
          <Input id="pf-from" type="date" value={draft.from} max={draft.to} onChange={(e) => setDraft((d) => ({ ...d, from: e.target.value }))} className="h-9 w-auto text-sm" />
          <span className="text-muted text-sm">→</span>
          <label className="sr-only" htmlFor="pf-to">{f.common.to}</label>
          <Input id="pf-to" type="date" value={draft.to} min={draft.from} onChange={(e) => setDraft((d) => ({ ...d, to: e.target.value }))} className="h-9 w-auto text-sm" />
          <button type="submit" className="h-9 rounded-lg bg-primary px-3 text-sm text-primary-fg">{f.common.apply}</button>
        </form>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------------------------- KPI tile
export function Growth({ pct, invert = false }: { pct: string | null; invert?: boolean }) {
  const { f } = useF();
  if (pct === null) return <span className="shrink-0 whitespace-nowrap text-xs text-muted">{f.dash.growthNA}</span>;
  const n = Number(pct); // display only (string from server, 1 decimal)
  const good = invert ? n < 0 : n > 0;
  const Icon = n > 0 ? ArrowUpRight : n < 0 ? ArrowDownRight : Minus;
  return (
    <span className={cn("inline-flex shrink-0 items-center gap-0.5 whitespace-nowrap text-xs font-medium tabular", n === 0 ? "text-muted" : good ? "text-success" : "text-danger")}>
      <Icon className="size-3.5" aria-hidden /><bdi dir="ltr">{n > 0 ? "+" : ""}{pct}%</bdi>
    </span>
  );
}

export function Kpi({ label, baisa, pct, text, growth, hint, invert, tone, testId }: {
  label: string; baisa?: number; text?: string; pct?: string | null; growth?: string | null; hint?: string; invert?: boolean;
  tone?: "default" | "brand"; testId?: string;
}) {
  const { f } = useF();
  return (
    <div data-testid={testId} className={cn("rounded-2xl border border-border bg-card p-4", tone === "brand" && "bg-gradient-to-b from-mint/70 to-card")}>
      <p className="text-xs text-muted">{label}</p>
      <p className={cn("mt-1 font-display text-xl font-semibold md:text-2xl", baisa !== undefined && baisa < 0 && "text-danger")}>
        {baisa !== undefined ? <Money baisa={baisa} /> : text !== undefined ? <bdi className="tabular">{text}</bdi> : pct !== undefined ? (pct === null ? f.common.na : <bdi dir="ltr">{pct}%</bdi>) : f.common.na}
      </p>
      <div className="mt-1 flex min-h-4 items-center justify-between gap-2">
        {growth !== undefined ? <Growth pct={growth} invert={invert} /> : <span />}
        {hint && <span className="truncate text-[0.68rem] text-muted" title={hint}>{hint}</span>}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------------------------- badges
const TYPE_VARIANT: Partial<Record<TxnType, "success" | "warning" | "brand" | "neutral" | "gold" | "danger">> = {
  sale: "success", other_income: "success", customer_payment: "brand", purchase: "gold", expense: "warning",
  supplier_payment: "gold", sale_return: "danger", purchase_return: "neutral", transfer: "neutral",
  owner_contribution: "brand", owner_withdrawal: "neutral",
};
export function TypeBadge({ type }: { type: TxnType }) {
  const { f } = useF();
  return <Badge variant={TYPE_VARIANT[type] ?? "neutral"}>{f.types[type]}</Badge>;
}

/** Horizontal bar list (single hue, magnitude). Values always shown as text; the bar is secondary. */
export function BarList({ rows, empty }: { rows: { key: string; label: React.ReactNode; value: number; sub?: React.ReactNode }[]; empty: string }) {
  if (!rows.length) return <p className="py-6 text-center text-sm text-muted">{empty}</p>;
  const max = Math.max(...rows.map((r) => Math.abs(r.value)), 1);
  return (
    <ul className="space-y-3">
      {rows.map((r) => (
        <li key={r.key}>
          <div className="mb-1 flex items-baseline justify-between gap-3 text-sm">
            <span className="min-w-0 truncate">{r.label}</span>
            <span className="shrink-0 font-medium"><Money baisa={r.value} />{r.sub}</span>
          </div>
          <div className="h-2 rounded-full bg-muted-bg" aria-hidden>
            <div className="h-2 rounded-full bg-chart-in" style={{ width: `${Math.max(2, (Math.abs(r.value) / max) * 100)}%` }} />
          </div>
        </li>
      ))}
    </ul>
  );
}
