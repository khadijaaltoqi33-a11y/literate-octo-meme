"use client";
import Link from "next/link";
import { ChevronDown, Languages, LogOut, Moon, Settings, Sun } from "lucide-react";
import { useTheme } from "next-themes";
import { Avatar } from "@/components/ui/misc";
import { Badge } from "@/components/ui/badge";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { useAuth } from "@/components/auth/auth-provider";
import { useToggleLocale } from "@/components/layout/preference-toggles";
import { useI18n } from "@/lib/i18n";

export function UserMenu({ settingsHref }: { settingsHref?: string }) {
  const { user, logout } = useAuth();
  const { m, locale } = useI18n();
  const { resolvedTheme, setTheme } = useTheme();
  const toggleLocale = useToggleLocale();
  if (!user) return null;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger className="flex min-h-11 items-center gap-2 rounded-xl px-1.5 hover:bg-muted-bg" data-testid="user-menu">
        <Avatar name={user.full_name} />
        <span className="hidden max-w-40 truncate text-sm font-medium md:block">{user.full_name}</span>
        <ChevronDown className="hidden size-4 text-muted md:block" aria-hidden />
      </DropdownMenuTrigger>
      <DropdownMenuContent className="w-64">
        <DropdownMenuLabel className="space-y-1">
          <p className="truncate text-sm font-semibold text-foreground">{user.full_name}</p>
          <p className="truncate" dir="ltr" style={{ textAlign: "start" }}>{user.email ?? user.phone}</p>
          <div className="flex flex-wrap gap-1 pt-1">
            <Badge variant="brand">{m.topbar.role[user.role]}</Badge>
            {user.is_demo && <Badge variant="gold">{m.common.demoAccount}</Badge>}
          </div>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        {settingsHref && (
          <DropdownMenuItem asChild><Link href={settingsHref}><Settings />{m.nav.settings}</Link></DropdownMenuItem>
        )}
        <DropdownMenuItem onSelect={(e) => { e.preventDefault(); void toggleLocale(); }}>
          <Languages />{locale === "ar" ? m.common.switchToEnglish : m.common.switchToArabic}
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={(e) => { e.preventDefault(); setTheme(resolvedTheme === "dark" ? "light" : "dark"); }}>
          {resolvedTheme === "dark" ? <Sun /> : <Moon />}{resolvedTheme === "dark" ? m.common.light : m.common.dark}
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={() => void logout()} className="text-danger [&_svg]:text-danger" data-testid="logout">
          <LogOut />{m.auth.logout}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
