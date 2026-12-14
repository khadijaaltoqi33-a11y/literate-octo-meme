import {
  Bot, Calculator, CreditCard, FileBarChart2, LayoutDashboard, LineChart, Package, Receipt, Settings,
  ShieldCheck, Users, Wallet, type LucideIcon,
} from "lucide-react";

export type ModuleKey =
  | "dashboard" | "assistant" | "transactions" | "products" | "parties" | "cashflow" | "insights"
  | "pricing" | "reports" | "passport" | "subscription" | "settings";

export type NavItem = {
  key: ModuleKey; href: string; icon: LucideIcon; group: "main" | "finance" | "intelligence" | "account";
  /** null = implemented and working now; otherwise the phase in which it will be built */
  phase: number | null;
};

export const NAV: NavItem[] = [
  { key: "dashboard", href: "/app", icon: LayoutDashboard, group: "main", phase: null },
  { key: "assistant", href: "/app/assistant", icon: Bot, group: "main", phase: null },
  { key: "transactions", href: "/app/transactions", icon: Receipt, group: "finance", phase: null },
  { key: "products", href: "/app/products", icon: Package, group: "finance", phase: null },
  { key: "parties", href: "/app/parties", icon: Users, group: "finance", phase: null },
  { key: "cashflow", href: "/app/cashflow", icon: Wallet, group: "finance", phase: null },
  { key: "insights", href: "/app/insights", icon: LineChart, group: "intelligence", phase: null },
  { key: "pricing", href: "/app/pricing", icon: Calculator, group: "intelligence", phase: null },
  { key: "reports", href: "/app/reports", icon: FileBarChart2, group: "intelligence", phase: null },
  { key: "passport", href: "/app/passport", icon: ShieldCheck, group: "intelligence", phase: null },
  { key: "subscription", href: "/app/subscription", icon: CreditCard, group: "account", phase: null },
  { key: "settings", href: "/app/settings", icon: Settings, group: "account", phase: null },
];

export const MOBILE_NAV: ModuleKey[] = ["dashboard", "transactions", "assistant", "reports"];
export const navByKey = (k: string) => NAV.find((n) => n.key === k);
