"use client";
import { createContext, useCallback, useContext, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import ar, { type Messages } from "@/messages/ar";
import en from "@/messages/en";

export type Locale = "ar" | "en";
export const LOCALE_COOKIE = "dafter_locale";
const DICTS: Record<Locale, Messages> = { ar, en };

type Ctx = {
  locale: Locale; dir: "rtl" | "ltr"; m: Messages;
  t: (path: string, vars?: Record<string, string | number>) => string;
  setLocale: (l: Locale) => void;
};
const I18nContext = createContext<Ctx | null>(null);

function lookup(obj: unknown, path: string): unknown {
  return path.split(".").reduce<unknown>((o, k) => (o && typeof o === "object" ? (o as Record<string, unknown>)[k] : undefined), obj);
}

export function interpolate(s: string, vars?: Record<string, string | number>) {
  return vars ? s.replace(/\{(\w+)\}/g, (_, k) => String(vars[k] ?? `{${k}}`)) : s;
}

export function I18nProvider({ initialLocale, children }: { initialLocale: Locale; children: React.ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(initialLocale);
  const router = useRouter();
  const setLocale = useCallback((l: Locale) => {
    document.cookie = `${LOCALE_COOKIE}=${l}; path=/; max-age=31536000; samesite=lax`;
    document.documentElement.lang = l;
    document.documentElement.dir = l === "ar" ? "rtl" : "ltr";
    setLocaleState(l);
    router.refresh();
  }, [router]);
  const value = useMemo<Ctx>(() => {
    const m = DICTS[locale];
    return {
      locale, m, dir: locale === "ar" ? "rtl" : "ltr", setLocale,
      t: (path, vars) => {
        const v = lookup(m, path);
        return typeof v === "string" ? interpolate(v, vars) : path;
      },
    };
  }, [locale, setLocale]);
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n() {
  const ctx = useContext(I18nContext);
  if (!ctx) throw new Error("useI18n must be used inside I18nProvider");
  return ctx;
}
