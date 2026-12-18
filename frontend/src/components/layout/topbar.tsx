"use client";
import { Logo } from "@/components/brand/logo";
import { Badge } from "@/components/ui/badge";
import { BusinessLogo } from "@/components/business/business-logo";
import type { Business } from "@/lib/api";
import { NotificationCenter } from "@/components/layout/notification-center";
import { UserMenu } from "@/components/layout/user-menu";
import { LocaleToggle, ThemeToggle } from "@/components/layout/preference-toggles";
import { useI18n } from "@/lib/i18n";

export function Topbar({ title, isDemo, settingsHref, business }: { title?: string; isDemo?: boolean; settingsHref?: string; business?: Business }) {
  const { m } = useI18n();
  return (
    <header className="sticky top-0 z-20 border-b border-border bg-background/85 backdrop-blur">
      <div className="flex h-16 items-center gap-3 px-4 md:px-8">
        <div className="flex items-center gap-2 lg:hidden"><Logo markClassName="size-8" />
          {business && <BusinessLogo businessId={business.id} name={business.name} version={business.logo_version} className="size-8 rounded-lg text-xs" />}</div>
        <div className="hidden min-w-0 items-center gap-2 lg:flex">
          {business && <BusinessLogo businessId={business.id} name={business.name} version={business.logo_version} className="size-9 text-sm" />}
          {title && <p className="truncate font-display font-semibold">{title}</p>}
          {isDemo && <Badge variant="gold">{m.common.demoData}</Badge>}
        </div>
        <div className="ms-auto flex items-center gap-1">
          <LocaleToggle className="hidden sm:inline-flex" />
          <ThemeToggle className="hidden sm:inline-flex" />
          <NotificationCenter />
          <UserMenu settingsHref={settingsHref} />
        </div>
      </div>
    </header>
  );
}
