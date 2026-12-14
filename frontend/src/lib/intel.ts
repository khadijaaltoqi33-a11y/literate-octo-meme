"use client";
import * as React from "react";
// Phase 4 — client types for the intelligence API (backend/app/intel/router.py). All amounts are integer baisa;
// percentages arrive as strings with one decimal (computed on the server, never re-derived here).
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useBiz } from "@/lib/finance";

export type Sufficiency = "insufficient" | "limited" | "adequate" | "seasonal";
export type Evaluation = {
  backtest_points: number; mae_baisa: number; rmse_baisa: number; wape_pct: string | null;
  naive_mae_baisa: number; skill_vs_naive_pct: string | null; selection_bias_note: boolean;
};
export type FPoint = { month: string; value: number; low: number; high: number };
export type SeriesFc = {
  status: Sufficiency; method: string | null; months_used: number; horizon: number; horizon_capped?: boolean;
  evaluation: Evaluation | null; candidates?: { method: string; mae_baisa: number; wape_pct: string | null }[];
  interval_basis?: string; points: FPoint[];
};
export type HistMonth = {
  month: string; revenue_baisa: number; expenses_baisa: number; cogs_baisa: number; opex_baisa: number;
  net_profit_baisa: number; cash_in_baisa: number; cash_out_baisa: number; net_cash_baisa: number; transactions: number;
};
export type CashPoint = { month: string; balance: number; pessimistic: number; optimistic: number; inflow: number; outflow: number };
/** Product demand errors are quantities (decimal strings), not money. */
export type QtyEvaluation = {
  backtest_points: number; mae_qty: string; rmse_qty: string; wape_pct: string | null; naive_mae_qty: string;
  skill_vs_naive_pct: string | null; selection_bias_note: boolean;
};
export type ProductFc = {
  product_id: string; name: string; months_with_sales: number; last_6_active: number; total_qty: string;
  status: Sufficiency; method: string | null; evaluation: QtyEvaluation | null;
  points: { month: string; qty: string; low: string; high: string }[];
};
export type Forecast = {
  as_of: string; is_demo: boolean; months_used: number; sufficiency: Sufficiency; max_horizon: number;
  requested_horizon: number;
  thresholds: { min_months: number; backtest_min_months: number; seasonal_min_months: number; ml_min_months: number };
  history: HistMonth[]; current_month: HistMonth & { partial: boolean; through: string };
  revenue: SeriesFc; expenses: SeriesFc; cash_in: SeriesFc; cash_out: SeriesFc;
  profit: { status: Sufficiency; method: string; points: FPoint[] };
  cash: {
    status: Sufficiency; path: CashPoint[]; threshold_baisa: number; shortfall: "none" | "possible" | "likely";
    shortfall_month: string | null; funding_need_baisa: number; funding_need_pessimistic_baisa: number;
  };
  seasonality: {
    status: "insufficient" | "observed_once" | "confirmed" | "none"; months_used: number;
    peak_months?: number[]; low_months?: number[]; indices?: { month: number; index_pct: string; consistent?: boolean }[]; years?: number; [k: string]: unknown;
  };
  products: ProductFc[];
  ml_evaluation: { eligible: boolean; used: boolean; min_months: number; months_available: number };
  limitations: string[]; cash_balance_baisa: number; receivables_baisa: number; payables_baisa: number;
};

export type HealthComponent = {
  code: string; weight: number; available: boolean; score: number | null;
  inputs: Record<string, string | number | null>; reason: string | null;
};
export type Health = {
  status: "ok" | "insufficient"; reasons: string[]; components: HealthComponent[]; months_used: number;
  as_of_month: string | null; disclaimer: string; score: number | null; band: "strong" | "fair" | "attention" | null;
  strengths: string[]; risks: string[]; improvements: string[];
  history: { month: string; score: number | null; status: string; components: Record<string, number | null> }[];
  is_demo: boolean; low_cash_threshold_baisa: number; weights: Record<string, number>;
};

export type RecText = { title: string; detected: string; why: string; action: string };
export type Rec = {
  id: string; code: string; kind: "risk" | "opportunity" | "anomaly" | "summary" | "report" | "info";
  severity: "info" | "warning" | "serious" | "critical"; subject_key: string; period_key: string;
  text: { ar: RecText; en: RecText }; evidence: Record<string, unknown>;
  impact: { amount_baisa: number; basis: string } | null; confidence: "high" | "medium" | "low";
  confidence_reason: string; action: { code: string; link: string };
  status: "new" | "seen" | "done" | "dismissed" | "resolved"; feedback: "useful" | "not_useful" | null; feedback_reason: string | null;
  source: string; created_at: string; updated_at: string;
};
export type RecList = { items: Rec[]; counts: Record<string, number>; last_run_at: string | null };
export type MonitorSettings = {
  low_cash_baisa: number; expense_increase_pct: number; receivable_days: number; weekly_summary: boolean;
  monthly_report: boolean; notify_min_severity: Rec["severity"]; last_run_at: string | null;
};
export type Notif = {
  id: string; type: string; severity: Rec["severity"]; title: { ar: string; en: string }; link: string;
  recommendation_id: string | null; read: boolean; created_at: string;
};

export const HORIZONS = [3, 6, 12] as const;

/** The six insight questions in the form the (Arabic) understanding engine is tested on. The UI shows them in the
 * user's language but always sends this text, so the buttons work in English too. */
export const INSIGHT_QUESTIONS_AR = [
  "كيف وضع مشروعي هذا الشهر؟", "ليش الأرباح انخفضت؟", "أي منتج يحقق أعلى ربح؟", "كيف أقدر أقلل المصاريف؟",
  "هل أحتاج أرفع سعر المنتج؟", "هل عندي مشكلة في السيولة؟",
] as const;
export const FEEDBACK_REASONS = ["wrong_data", "not_relevant", "already_known", "unclear", "other"] as const;

export function useForecast(horizon: number) {
  const { base } = useBiz();
  return useQuery({
    queryKey: ["intel", "forecast", base, horizon], enabled: !!base,
    queryFn: () => api<Forecast>(`${base}/intel/forecast?horizon=${horizon}`),
  });
}
export function useHealth() {
  const { base } = useBiz();
  return useQuery({ queryKey: ["intel", "health", base], enabled: !!base, queryFn: () => api<Health>(`${base}/intel/health`) });
}
export function useRecs(status: string) {
  const { base } = useBiz();
  return useQuery({
    queryKey: ["intel", "recs", base, status], enabled: !!base,
    queryFn: () => api<RecList>(`${base}/intel/recommendations?status=${status}&limit=50`),
  });
}
export function useNotifications() {
  const { base } = useBiz();
  return useQuery({
    queryKey: ["intel", "notifications", base], enabled: !!base, refetchInterval: 120_000,
    queryFn: () => api<{ unread: number; items: Notif[] }>(`${base}/intel/notifications?limit=15`),
  });
}

/** Only in-app paths the server allow-lists are followed (defence in depth; the server validates too). */
export const safeLink = (l: string | null | undefined) =>
  l && /^\/app(\/[a-z]+)*(\/[0-9a-f-]{36})?(\?[a-z_]+=[\w-]+(&[a-z_]+=[\w-]+)*)?$/.test(l) ? l : "/app/insights";

/** Isolates ISO dates/months and decimal numbers inside server-written Arabic sentences so the bidi algorithm
 * does not flip them ("2026-11" must not read "11-2026"). Display only. */
export function bidiText(s: string): React.ReactNode {
  const parts = s.split(/(\d{4}-\d{2}(?:-\d{2})?)/);
  if (parts.length === 1) return s;
  return parts.map((x, i) => (i % 2 ? React.createElement("bdi", { key: i, dir: "ltr", className: "tabular" }, x) : x));
}
