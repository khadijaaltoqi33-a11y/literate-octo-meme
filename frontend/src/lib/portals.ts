"use client";
// Phase 5 API types (mirror backend/app/{platform,passport,econ,admin}) and shared hooks.
import { useQuery } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api";
import { useBiz } from "@/lib/finance";

export type Bi = { ar: string; en: string };
export type Org = { id: string; name: Bi; is_demo: boolean };

// ------------------------------------------------------------------------------------------------ plans
export type PlanCode = "free" | "professional" | "institutional";
export type Plan = {
  code: PlanCode; tier: string; audience: "business" | "organization"; name: Bi;
  monthly_price_baisa: number; annual_price_baisa: number; prices_illustrative: boolean; features: string[];
};
export type PlansOut = { plans: (Plan & { feature_labels?: Record<string, Bi> })[]; feature_labels: Record<string, Bi>; payments: "demo_mode"; note: Bi };
export type SubState = "active" | "trial" | "trial_ended" | "cancelled" | "expired" | "none";
export type SubscriptionOut = {
  plan: PlanCode; state: SubState; features: string[];
  subscription: null | {
    plan_code: PlanCode; cycle: "monthly" | "annual"; status: string; price_baisa: number; started_at: string | null;
    current_period_end: string | null; trial_ends_at: string | null; demo_mode: boolean;
  };
};
export type Flags = { passport_sharing: boolean; econ_live_source: boolean; subscription_demo_checkout: boolean; ai_voice: boolean };

export function usePlans() {
  // The server sends feature labels per plan; merge them into one lookup for the UI.
  return useQuery({
    queryKey: ["plans"], staleTime: 300_000,
    queryFn: () => api<PlansOut>("/plans"),
    select: (d) => ({ ...d, feature_labels: Object.assign({}, d.feature_labels, ...d.plans.map((p) => p.feature_labels ?? {})) as Record<string, Bi> }),
  });
}
export function useFlags() {
  return useQuery({ queryKey: ["flags"], queryFn: () => api<Flags>("/flags"), staleTime: 60_000 });
}
export function useSubscription() {
  const { id, base } = useBiz();
  return useQuery({ queryKey: ["subscription", id], queryFn: () => api<SubscriptionOut>(`${base}/subscription`), enabled: !!id });
}

/** 402 from a plan-gated endpoint. The feature is named in details. */
export function planRequired(e: unknown): string | null {
  if (e instanceof ApiError && e.status === 402 && e.body.code === "plan_required") {
    return ((e.body.details as { feature?: string } | undefined)?.feature) ?? "";
  }
  return null;
}
export const isDisabled = (e: unknown) => e instanceof ApiError && e.status === 503 && e.body.code === "feature_disabled";

// ------------------------------------------------------------------------------------------------ passport
export const SECTIONS = ["profile", "revenue", "expenses", "profit", "cash_flow", "indicators", "completeness", "health"] as const;
export type SectionKey = (typeof SECTIONS)[number];
export type Period = { from: string; to: string; months: number; requested_months: number; complete_months_only: boolean };

export type Sections = Partial<{
  profile: {
    name: string; sector: string; wilayat: string; governorate: string; products_description: string;
    payment_methods: string[]; recording_method: string; first_record: string | null; on_dafter_since: string;
  };
  revenue: { monthly: { month: string; revenue_baisa: number }[]; total_baisa: number; average_monthly_baisa: number; highest_month: string | null; lowest_month: string | null };
  expenses: {
    monthly: { month: string; expenses_baisa: number; cogs_baisa: number; opex_baisa: number }[]; total_baisa: number;
    average_monthly_baisa: number; top_categories: { key: string | null; name_ar: string; name_en: string; total_baisa: number; share_pct: string }[];
  };
  profit: { monthly: { month: string; net_profit_baisa: number; margin_pct: string | null }[]; total_baisa: number; net_margin_pct: string | null; profitable_months: number; months: number };
  cash_flow: { monthly: { month: string; cash_in_baisa: number; cash_out_baisa: number; net_cash_baisa: number }[]; total_in_baisa: number; total_out_baisa: number; cash_balance_end_baisa: number };
  indicators: {
    net_margin_pct: string | null; gross_margin_pct: string | null; expense_ratio_pct: string | null; revenue_growth_pct: string | null;
    revenue_growth_basis: string; revenue_volatility_cv_pct: string | null; cash_cover_months: string | null;
    receivables_end_baisa: number; payables_end_baisa: number; cash_balance_end_baisa: number;
  };
  completeness: { months_in_period: number; months_with_records: number; transactions: number; sales_with_cost_pct: string | null; record_completeness_score: number };
  health: { status: "ok" | "insufficient"; score: number | null; band: string | null; reasons: string[]; as_of_month: string; components: { code: string; score: number | null; available: boolean }[]; disclaimer: string };
}>;

export type Snapshot = {
  schema: string; passport_id: string; version: number; business_id: string; is_demo: boolean; currency: string;
  period: Period; generated_at: string; data_basis: { code: string } & Bi; sections: Sections;
  shared_sections?: SectionKey[]; share?: { purpose: string; consent_id: string; expires_at: string; organization: Bi };
};
export type PassportMeta = { id: string; version: number; period_from: string; period_to: string; months: number; generated_at: string; code: string };
export type PassportDetail = PassportMeta & { snapshot: Snapshot; integrity: boolean; verify_url: string };
export type PassportOverview = {
  passports: PassportMeta[]; periods: number[]; sections: SectionKey[]; organizations: Org[];
  share_default_days: number; share_max_days: number; sharing_enabled: boolean; is_demo: boolean;
};
export type Preview = {
  passport: PassportMeta; organization: Org; sections: SectionKey[]; not_shared: SectionKey[]; days: number; expires_at: string;
  snapshot: Snapshot; preview_digest: string; consent_version: string; consent_text: Bi;
};
export type GrantStatus = "active" | "expired" | "revoked";
export type Grant = {
  id: string; passport_id: string; organization: Org; sections: SectionKey[]; purpose: string; created_at: string;
  expires_at: string; revoked_at: string | null; status: GrantStatus; code: string; consent_id: string;
  accesses?: number; last_access_at?: string | null; link?: string; link_shown_once?: boolean;
};
export type Access = { id: string; grant_id: string; action: string; occurred_at: string; actor: string | null; organization: Bi | null };
export type Consent = { id: string; type: string; granted: boolean; version: string; subject_id: string | null; created_at: string };
export type SharesOut = { shares: Grant[]; access: Access[]; consents: Consent[] };
export type InfoRequest = {
  id: string; grant_id: string; items: string[]; message: string; status: "open" | "answered" | "declined"; response: string | null;
  created_at: string; responded_at: string | null; organization: Org | null; requested_by: string | null; business_name?: string;
};
export const INFO_ITEMS = ["more_history", "bank_statements", "explain_changes", "receivables_detail", "business_plan", "other"] as const;

// ------------------------------------------------------------------------------------------------ financier
export type License = { active: boolean; reason: string; features: string[]; seats: number | null; cycle: string | null; current_period_end: string | null; demo_mode: boolean };
export type ProfileCard = {
  grant_id: string; business: { name: string; sector: string; wilayat: string }; sections: SectionKey[]; shared_at: string;
  expires_at: string; period: Period; is_demo: boolean; purpose: string;
  health: { status: string; score: number | null; band: string | null } | null; average_monthly_revenue_baisa: number | null;
};
export type FinOverview = {
  organization: Org; license: License;
  counts: { active_profiles: number; expiring_soon: number; open_requests: number; answered_requests: number };
  profiles: ProfileCard[]; requests: InfoRequest[]; policy: { auto_decisions: false; data_basis: string };
};
export type FinProfile = { card: ProfileCard; snapshot: Snapshot; integrity: boolean; code: string; requests: InfoRequest[]; info_items: string[]; policy: { auto_decisions: false } };

// ------------------------------------------------------------------------------------------------ economy
export type EconRow = {
  suppressed: boolean; businesses?: number; revenue_baisa?: number; expenses_baisa?: number;
  avg_monthly_revenue_per_business_baisa?: number; expense_ratio_pct?: string | null; revenue_growth_pct?: string | null;
  expense_growth_pct?: string | null; transactions_growth_pct?: string | null; need_businesses?: number; financing_need_baisa?: number;
  wilayat?: string; sector?: string; share_of_businesses_pct?: string | null; share_of_revenue_pct?: string | null; reason?: string;
};
export type EconOverview = {
  meta: {
    source: "synthetic" | "live"; synthetic: boolean; k: number; months: number; period: { from: string; to: string };
    previous_period: { from: string; to: string }; filters: { wilayat: string | null; sector: string | null };
    rounding: { totals_omr: number; averages_omr: number; percent_decimals: number }; label: Bi | null;
  };
  total: EconRow; suppressed_all: boolean; regional_growth_pct: string | null;
  wilayats: EconRow[]; sectors: EconRow[]; matrix: EconRow[];
  monthly: { month: string; businesses: number; revenue_baisa: number; expenses_baisa: number; expense_ratio_pct: string | null; expense_index: string | null }[];
  challenges: { challenge: string; businesses: number; base: number; share_pct: string }[];
  opportunities: { wilayat: string; sector: string; businesses: number; revenue_growth_pct: string; transactions_growth_pct: string; regional_growth_pct: string; rule: string }[];
  demand: { sector: string; transactions_growth_pct: string | null; revenue_growth_pct: string | null }[];
  suppression: { groups_suppressed: number; matrix_cells_hidden_or_empty: number; complementary: number };
};
export type EconMeta = {
  organization: { name: Bi; is_demo: boolean }; license: License; wilayats: string[]; sectors: string[]; challenges: string[];
  k: number; sources: ("synthetic" | "live")[]; periods: number[];
};
