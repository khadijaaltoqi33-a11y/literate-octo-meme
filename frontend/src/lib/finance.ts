"use client";
// Types mirror backend/app/finance/schemas.py. Amounts are integer baisa; quantities/percentages are decimal strings.
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useCurrentBusiness } from "@/lib/use-business";

export type TxnType =
  | "sale" | "purchase" | "expense" | "other_income" | "sale_return" | "purchase_return"
  | "customer_payment" | "supplier_payment" | "transfer" | "owner_contribution" | "owner_withdrawal";
export const TXN_TYPES: TxnType[] = [
  "sale", "purchase", "expense", "other_income", "sale_return", "purchase_return",
  "customer_payment", "supplier_payment", "transfer", "owner_contribution", "owner_withdrawal",
];
export type Method = "cash" | "bank_transfer" | "credit";

export type Txn = {
  id: string; business_id: string; seq: number; type: TxnType; status: "confirmed" | "voided"; txn_date: string;
  party_id: string | null; party_name: string | null; category_id: string | null;
  category_name_ar: string | null; category_name_en: string | null;
  product_name: string | null; quantity: string | null; unit_price_baisa: number | null; items_count: number;
  subtotal_baisa: number; discount_baisa: number; total_baisa: number; paid_now_baisa: number;
  paid_total_baisa: number; outstanding_baisa: number; payment_method: Method; transfer_to: Method | null;
  description: string; source: string; confirmation_status: string; confirmed_at: string;
  related_id: string | null; supersedes_id: string | null; superseded_by_id: string | null;
  voided_at: string | null; void_reason: string | null; created_at: string;
};
export type Allocation = {
  id: string; open_item_id: string; open_item_transaction_id: string; open_item_transaction_seq: number;
  source_transaction_id: string; source_transaction_seq: number; amount_baisa: number; created_at: string;
  reversed_at: string | null;
};
export type TxnDetail = Txn & {
  items: { id: string; product_id: string | null; product_name: string | null; description: string; quantity: string;
    unit_price_baisa: number; line_total_baisa: number; unit_cost_baisa: number }[];
  journal: { entry_kind: string; account_code: string; account_name_ar: string; account_name_en: string;
    debit_baisa: number; credit_baisa: number }[];
  allocations_received: Allocation[]; allocations_made: Allocation[];
  open_item_id: string | null; due_date: string | null;
  history: { action: string; occurred_at: string; meta: Record<string, unknown> }[];
};
export type TxnPage = { items: Txn[]; total: number; limit: number; offset: number; sum_total_baisa: number };

export type Product = {
  id: string; kind: "product" | "service"; name: string; category: string | null; unit: string; description: string;
  price_baisa: number; unit_cost_baisa: number; unit_margin_baisa: number; unit_margin_pct: string | null;
  track_inventory: boolean; stock_qty: string | null; archived: boolean; aliases: string[]; created_at: string;
};
export type ProductStats = {
  product_id: string | null; name: string; quantity_sold: string; revenue_baisa: number; cost_baisa: number;
  profit_baisa: number; margin_pct: string | null; transactions: number;
};
export type ProductDetail = Product & {
  stats: ProductStats; can_delete: boolean;
  history: { transaction_id: string; seq: number; type: TxnType; txn_date: string; status: string; quantity: string;
    unit_price_baisa: number; line_total_baisa: number; unit_cost_baisa: number }[];
};
export type Party = {
  id: string; kind: "customer" | "supplier" | "both"; name: string; phone: string | null; notes: string;
  archived: boolean; receivable_baisa: number; payable_baisa: number; open_items: number; created_at: string;
};
export type OpenItem = {
  id: string; transaction_id: string; transaction_seq: number; transaction_type: TxnType; txn_date: string;
  due_date: string | null; party_id: string; party_name: string; direction: "receivable" | "payable";
  original_baisa: number; outstanding_baisa: number; status: string; age_days: number;
};
export type Category = { id: string; kind: "expense" | "income"; key: string | null; name_ar: string; name_en: string; is_system: boolean };

export type PeriodKey = "today" | "week" | "month" | "quarter" | "year" | "custom" | "all";
export type Pnl = {
  gross_sales: number; discounts: number; returns: number; net_sales: number; other_income: number;
  total_revenue: number; cogs: number; gross_profit: number; expenses: number; net_profit: number;
  gross_margin_pct: string | null; net_margin_pct: string | null;
};
export type Dashboard = {
  period: { key: PeriodKey; from: string; to: string }; previous_period: { from: string; to: string };
  pnl: Pnl; previous_pnl: Pnl;
  position: { cash: number; bank: number; cash_balance: number; receivables: number; payables: number; inventory: number };
  cash_flow: { cash_in_baisa: number; cash_out_baisa: number; net_baisa: number };
  growth: { revenue_pct: string | null; gross_sales_pct: string | null; net_profit_pct: string | null; expenses_pct: string | null; monthly_revenue_pct: string | null };
  monthly: { month: string; revenue_baisa: number; gross_sales_baisa: number; expenses_baisa: number; net_profit_baisa: number;
    cash_in_baisa: number; cash_out_baisa: number; growth_pct: string | null }[];
  trend: { bucket: string; cash_in_baisa: number; cash_out_baisa: number; net_baisa: number; balance_baisa: number }[];
  trend_bucket: "day" | "month";
  best_selling: ProductStats[]; most_profitable: ProductStats[];
  expense_categories: { category_id: string | null; name_ar: string; name_en: string; total_baisa: number; share_pct: string | null }[];
  receivables_aging: { bucket: string; amount_baisa: number }[];
  top_debtors: { party_id: string; name: string; amount_baisa: number; open_items: number }[];
  top_creditors: { party_id: string; name: string; amount_baisa: number; open_items: number }[];
  data_quality: { product_sales_baisa: number; sales_without_cost_baisa: number; sales_without_cost_pct: string | null };
  transactions_count: number; has_data: boolean;
};

/** Base path of the current business, e.g. /businesses/<uuid>. */
export function useBiz() {
  const { membership, data } = useCurrentBusiness();
  const id = membership?.business_id;
  return { id, base: id ? `/businesses/${id}` : null, business: data, isDemo: !!data?.is_demo };
}

export function useCategories(kind?: "expense" | "income") {
  const { base } = useBiz();
  return useQuery({ queryKey: ["categories", base, kind], enabled: !!base,
    queryFn: () => api<Category[]>(`${base}/categories${kind ? `?kind=${kind}` : ""}`) });
}
export function useProducts(includeArchived = false) {
  const { base } = useBiz();
  return useQuery({ queryKey: ["products", base, includeArchived], enabled: !!base,
    queryFn: () => api<Product[]>(`${base}/products${includeArchived ? "?include_archived=true" : ""}`) });
}
export function useParties(kind?: "customer" | "supplier") {
  const { base } = useBiz();
  return useQuery({ queryKey: ["parties", base, kind], enabled: !!base,
    queryFn: () => api<Party[]>(`${base}/parties${kind ? `?kind=${kind}` : ""}`) });
}

export const newIdempotencyKey = () =>
  "ui-" + (globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`);

/** Today's date in Asia/Muscat as YYYY-MM-DD. */
export function todayMuscat(): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Muscat" }).format(new Date());
}

// ---- Exact preview arithmetic for forms (the server recomputes and is authoritative) -------------------------
/** "12.5" -> 12500 baisa using string math only (no floats). Returns null when invalid. */
export function omrToBaisa(s: string): number | null {
  const t = s.trim().replace(/[٠-٩]/g, (d) => String("٠١٢٣٤٥٦٧٨٩".indexOf(d))).replace("٫", ".").replace(/,/g, "");
  if (!/^\d{1,9}(\.\d{1,3})?$/.test(t)) return null;
  const [i, f = ""] = t.split(".");
  return Number(i) * 1000 + Number((f + "000").slice(0, 3));
}
/** Quantity string -> thousandths (integer). */
export function qtyToMilli(s: string): number | null {
  const t = s.trim().replace(/[٠-٩]/g, (d) => String("٠١٢٣٤٥٦٧٨٩".indexOf(d))).replace("٫", ".");
  if (!/^\d{1,7}(\.\d{1,3})?$/.test(t)) return null;
  const [i, f = ""] = t.split(".");
  const v = Number(i) * 1000 + Number((f + "000").slice(0, 3));
  return v > 0 ? v : null;
}
/** unit baisa x quantity (thousandths), rounded half-up to the baisa — same rule as the server. */
export function lineTotal(unitBaisa: number, qtyMilli: number): number {
  const p = BigInt(unitBaisa) * BigInt(qtyMilli);
  return Number((p + BigInt(500)) / BigInt(1000));
}
/** Integer baisa -> plain "12.500" (input prefill / API strings). Keeps the sign for amounts between -1 and 0. */
export const baisaToOmr = (b: number) =>
  `${b < 0 ? "-" : ""}${Math.trunc(Math.abs(b) / 1000)}.${String(Math.abs(b) % 1000).padStart(3, "0")}`;

export const MONEY_TYPES_WITH_ITEMS: TxnType[] = ["sale", "purchase", "sale_return", "purchase_return"];
export const CREDIT_TYPES: TxnType[] = ["sale", "purchase", "expense", "other_income"];
export const DISCOUNT_TYPES: TxnType[] = ["sale", "purchase", "expense", "other_income"];
export const PARTY_TYPES: Partial<Record<TxnType, "customer" | "supplier">> = {
  sale: "customer", sale_return: "customer", other_income: "customer", customer_payment: "customer",
  purchase: "supplier", purchase_return: "supplier", expense: "supplier", supplier_payment: "supplier",
};
export const INFLOW_TYPES: TxnType[] = ["sale", "other_income", "customer_payment", "owner_contribution", "purchase_return"];
