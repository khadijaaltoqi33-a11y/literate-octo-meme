"use client";
import Link from "next/link";
import { notFound, useParams } from "next/navigation";
import { Construction } from "lucide-react";
import { Button } from "@/components/ui/button";
import { StatusBadge } from "@/components/dashboard/status";
import { navByKey } from "@/lib/nav";
import { useI18n } from "@/lib/i18n";

/** Honest placeholder for modules scheduled in later phases. Contains no data and no fake functionality. */
export default function ModulePlaceholder() {
  const { module } = useParams<{ module: string }>();
  const item = navByKey(module);
  const { m, t } = useI18n();
  if (!item || item.phase === null) notFound();
  const Icon = item.icon;
  return (
    <div className="mx-auto max-w-xl py-10 text-center animate-fade-up" data-testid="module-placeholder">
      <div className="mx-auto mb-6 grid size-16 place-items-center rounded-2xl bg-mint text-primary"><Icon className="size-7" /></div>
      <div className="mb-3 flex justify-center"><StatusBadge phase={item.phase} /></div>
      <h1 className="text-2xl font-bold text-brand">{m.nav[item.key]}</h1>
      <div className="mt-6 rounded-2xl border border-dashed border-border bg-card p-6 text-start">
        <p className="flex items-center gap-2 font-display font-semibold"><Construction className="size-5 text-warning" />{m.modules.placeholderTitle}</p>
        <p className="mt-2 text-sm text-muted">{m.modules.placeholderBody}</p>
        <p className="mt-2 text-sm text-muted">{t("modules.soonNote", { phase: t("common.phase", { n: item.phase }) })}</p>
      </div>
      <Button asChild variant="secondary" className="mt-6"><Link href="/app">{m.modules.backToDashboard}</Link></Button>
    </div>
  );
}
