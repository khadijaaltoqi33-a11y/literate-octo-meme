"use client";
import { CheckCircle2, Lock } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { useI18n } from "@/lib/i18n";

/** The single visual language for "working now" vs "not built yet". */
export function StatusBadge({ phase }: { phase: number | null }) {
  const { m, t } = useI18n();
  return phase === null
    ? <Badge variant="success"><CheckCircle2 />{m.common.working}</Badge>
    : <Badge variant="outline"><Lock />{t("common.phase", { n: phase })}</Badge>;
}
