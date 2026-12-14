"use client";
import Link from "next/link";
import { Lock, PauseCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { isDisabled, planRequired, usePlans } from "@/lib/portals";
import { useP5 } from "@/messages/p5";

/** Shown when a plan-gated endpoint answers 402 (the server decides entitlement, never the client). */
export function UpgradeCard({ feature }: { feature: string }) {
  const { t, fmt, L } = useP5();
  const plans = usePlans();
  const label = L(plans.data?.feature_labels[feature]) || feature;
  return (
    <Card data-testid="upgrade-card" className="border-accent/40 bg-gradient-to-b from-accent-bg/60 to-card">
      <CardContent className="flex flex-col items-start gap-3 p-6 sm:flex-row sm:items-center">
        <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-accent/15 text-accent-ink"><Lock className="size-5" /></span>
        <div className="flex-1">
          <p className="font-display font-semibold text-brand">{t.upgrade.title}</p>
          <p className="mt-1 text-sm text-muted">{fmt(t.upgrade.body, { f: label })}</p>
        </div>
        <Button asChild><Link href="/app/subscription">{t.upgrade.cta}</Link></Button>
      </CardContent>
    </Card>
  );
}

export function DisabledCard() {
  const { t } = useP5();
  return (
    <Card data-testid="feature-disabled" className="border-dashed">
      <CardContent className="flex items-center gap-3 p-6 text-sm text-muted"><PauseCircle className="size-5 text-warning" />{t.upgrade.disabled}</CardContent>
    </Card>
  );
}

/** Renders the upgrade/disabled card for a gate error, else null (caller shows its usual error). */
export function GateNotice({ error }: { error: unknown }) {
  const f = planRequired(error);
  if (f !== null) return <UpgradeCard feature={f} />;
  if (isDisabled(error)) return <DisabledCard />;
  return null;
}
export const isGate = (e: unknown) => planRequired(e) !== null || isDisabled(e);
