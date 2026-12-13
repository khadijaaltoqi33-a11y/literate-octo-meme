"use client";
import { formatBaisa } from "@/lib/money";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";

/** Renders an OMR amount with correct bidi in both directions ("45.500 ر.ع" / "OMR 45.500"). */
export function Money({ baisa, className }: { baisa: number; className?: string }) {
  const { locale } = useI18n();
  return <bdi className={cn("tabular whitespace-nowrap", className)}>{formatBaisa(baisa, locale)}</bdi>;
}
