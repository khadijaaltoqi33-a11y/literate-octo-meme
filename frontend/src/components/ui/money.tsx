"use client";
import { formatBaisa } from "@/lib/money";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";

/** Renders an OMR amount with correct bidi in both directions ("45.500 ر.ع" / "OMR 45.500"). */
export function Money({ baisa, className }: { baisa: number; className?: string }) {
  const { locale } = useI18n();
  // Arabic: an explicit RTL isolate + the LRM from formatBaisa renders negatives as "ر.ع -622.750", matching positives.
  return <bdi dir={locale === "ar" ? "rtl" : undefined} className={cn("tabular whitespace-nowrap", className)}>{formatBaisa(baisa, locale)}</bdi>;
}
