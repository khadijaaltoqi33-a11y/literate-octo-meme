"use client";
// Phase 4 — smart insights: business health indicator, proactive recommendations, alert settings and grounded Q&A.
import * as React from "react";
import { useSearchParams } from "next/navigation";
import { FlaskConical } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { HealthSection } from "@/components/intel/health";
import { RecsSection } from "@/components/intel/recs";
import { AlertSettings, AskInsights } from "@/components/intel/settings-ask";
import { useBiz } from "@/lib/finance";
import { useI18n } from "@/lib/i18n";
import { useIntelT } from "@/messages/intel";

export default function InsightsPage() {
  return <React.Suspense><Insights /></React.Suspense>;
}

function Insights() {
  const { m } = useI18n();
  const { t } = useIntelT();
  const { isDemo } = useBiz();
  const sp = useSearchParams();
  const rec = sp.get("rec");
  const highlight = rec && /^[0-9a-f-]{36}$/.test(rec) ? rec : null;
  return (
    <div className="space-y-4" data-testid="insights-page">
      <header className="space-y-1">
        <h1 className="text-2xl font-bold text-brand">{m.nav.insights}</h1>
        <p className="max-w-3xl text-sm text-muted">{t.page.subtitle}</p>
        {isDemo && <Badge variant="gold" data-testid="demo-label"><FlaskConical />{t.demo}</Badge>}
      </header>
      <HealthSection />
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_22rem] xl:grid-cols-[minmax(0,1fr)_26rem]">
        <div className="min-w-0">
          <RecsSection highlight={highlight} />
        </div>
        <div className="min-w-0 space-y-4">
          <AskInsights />
          <AlertSettings />
        </div>
      </div>
    </div>
  );
}
