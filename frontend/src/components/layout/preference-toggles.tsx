"use client";
import { Languages, Moon, Sun } from "lucide-react";
import { useTheme } from "next-themes";
import { useSyncExternalStore } from "react";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/i18n";
import { useAuth } from "@/components/auth/auth-provider";
import { api, type Me } from "@/lib/api";
import { cn } from "@/lib/utils";

export function useToggleLocale() {
  const { locale, setLocale } = useI18n();
  const { user, setUser } = useAuth();
  return async () => {
    const next = locale === "ar" ? "en" : "ar";
    setLocale(next);
    if (user) {
      try { setUser(await api<Me>("/auth/me/locale", { method: "PATCH", body: { locale: next } })); } catch { /* preference still saved in cookie */ }
    }
  };
}

export function LocaleToggle({ className }: { className?: string }) {
  const { locale, m } = useI18n();
  const toggle = useToggleLocale();
  return (
    <Button variant="ghost" size="sm" onClick={toggle} className={className} data-testid="locale-toggle"
      aria-label={locale === "ar" ? "Switch to English" : "التبديل إلى العربية"}>
      <Languages /> <span>{locale === "ar" ? m.common.switchToEnglish : m.common.switchToArabic}</span>
    </Button>
  );
}

export function ThemeToggle({ className }: { className?: string }) {
  const { resolvedTheme, setTheme } = useTheme();
  const { m } = useI18n();
  const mounted = useSyncExternalStore(() => () => {}, () => true, () => false);
  const dark = mounted && resolvedTheme === "dark";
  return (
    <Button variant="ghost" size="icon" className={cn("size-9", className)} data-testid="theme-toggle"
      aria-label={dark ? m.common.light : m.common.dark} onClick={() => setTheme(dark ? "light" : "dark")}>
      {dark ? <Sun /> : <Moon />}
    </Button>
  );
}

export function PreferenceToggles() {
  return (<div className="flex items-center gap-1"><LocaleToggle /><ThemeToggle /></div>);
}
