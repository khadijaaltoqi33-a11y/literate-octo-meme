"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Lock } from "lucide-react";
import { Logo } from "@/components/brand/logo";
import { BusinessLogo } from "@/components/business/business-logo";
import type { Business } from "@/lib/api";
import { NAV, type NavItem } from "@/lib/nav";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";

export function isActive(pathname: string, href: string) {
  return href === "/app" ? pathname === "/app" : pathname === href || pathname.startsWith(href + "/");
}

export function NavLink({ item, onNavigate }: { item: NavItem; onNavigate?: () => void }) {
  const { m, t } = useI18n();
  const pathname = usePathname();
  const active = isActive(pathname, item.href);
  const Icon = item.icon;
  return (
    <Link href={item.href} onClick={onNavigate} aria-current={active ? "page" : undefined}
      className={cn(
        "group relative flex min-h-11 items-center gap-3 rounded-xl px-3 text-[0.94rem] transition-colors",
        active ? "bg-white/12 font-semibold text-white" : "text-sidebar-fg hover:bg-white/6 hover:text-white",
      )}>
      {active && <span className="absolute inset-y-2 start-0 w-1 rounded-full bg-accent" aria-hidden />}
      <Icon className="size-[1.1rem] shrink-0 opacity-90" aria-hidden />
      <span className="flex-1 truncate">{m.nav[item.key]}</span>
      {item.phase !== null && (
        <span className="inline-flex items-center gap-1 rounded-md bg-white/8 px-1.5 py-0.5 text-[0.68rem] text-sidebar-fg/80"
          title={t("modules.soonNote", { phase: t("common.phase", { n: item.phase }) })}>
          <Lock className="size-2.5" aria-hidden /><span className="sr-only">{t("common.phase", { n: item.phase })}</span><span aria-hidden>{item.phase}</span>
        </span>
      )}
    </Link>
  );
}

export function Sidebar({ business }: { business?: Business }) {
  const { m } = useI18n();
  const groups = ["main", "finance", "intelligence", "account"] as const;
  return (
    <aside className="fixed inset-y-0 start-0 z-30 hidden w-72 flex-col bg-sidebar lg:flex" aria-label={m.common.menu}>
      <div className="flex h-16 items-center px-5"><Logo inverted /></div>
      <nav className="flex-1 space-y-5 overflow-y-auto px-3 pb-6 pt-2">
        {groups.map((g) => (
          <div key={g}>
            <p className="mb-1.5 px-3 text-[0.7rem] font-medium uppercase tracking-wide text-sidebar-fg/55">{m.nav.groups[g]}</p>
            <div className="space-y-0.5">{NAV.filter((n) => n.group === g).map((n) => <NavLink key={n.key} item={n} />)}</div>
          </div>
        ))}
      </nav>
      {business && (
        <Link href="/app/settings" className="m-3 flex items-center gap-3 rounded-2xl bg-white/6 p-3 transition-colors hover:bg-white/10"
          data-testid="sidebar-business">
          <BusinessLogo businessId={business.id} name={business.name} version={business.logo_version} className="size-11 text-sm" />
          <span className="min-w-0">
            <span className="block truncate font-display text-sm font-semibold text-white">{business.name}</span>
            <span className="block truncate text-xs text-sidebar-fg/75">{m.wilayats[business.wilayat as keyof typeof m.wilayats] ?? business.wilayat}</span>
          </span>
        </Link>
      )}
    </aside>
  );
}
