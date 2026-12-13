"use client";
import { Logo } from "@/components/brand/logo";
import { Badge } from "@/components/ui/badge";
import { NotificationCenter } from "@/components/layout/notification-center";
import { UserMenu } from "@/components/layout/user-menu";
import { LocaleToggle, ThemeToggle } from "@/components/layout/preference-toggles";
import { useI18n } from "@/lib/i18n";

export function Topbar({ title, isDemo, settingsHref }: { title?: string; isDemo?: boolean; settingsHref?: string }) {
  const { m } = useI18n();
  return (
    <header className="sticky top-0 z-20 border-b border-border bg-background/85 backdrop-blur">
      <div className="flex h-16 items-center gap-3 px-4 md:px-8">
        <div className="lg:hidden"><Logo markClassName="size-8" /></div>
        <div className="hidden min-w-0 items-center gap-2 lg:flex">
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
