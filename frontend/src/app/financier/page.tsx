"use client";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Building2, CalendarClock, FileText, Inbox, Landmark } from "lucide-react";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/misc";
import { Money } from "@/components/ui/money";
import { useErrorText } from "@/components/finance/ui";
import { PortalFrame } from "@/components/layout/portal-frame";
import { PolicyNotice } from "@/components/p5/passport-view";
import { api } from "@/lib/api";
import type { FinOverview } from "@/lib/portals";
import { useP5 } from "@/messages/p5";

export default function FinancierPage() {
  const { t } = useP5();
  return (
    <PortalFrame portal="financier" icon={Landmark} title={t.fin.title} subtitle={t.fin.subtitle}>
      <Dashboard />
    </PortalFrame>
  );
}

function Dashboard() {
  const { t, fmt, L, date, m } = useP5();
  const errText = useErrorText();
  const q = useQuery({ queryKey: ["fin-overview"], queryFn: () => api<FinOverview>("/financier/overview") });
  if (q.isError) return <Alert variant="danger">{errText(q.error)}</Alert>;
  const d = q.data;
  if (!d) return <Skeleton className="h-96" />;
  return (
    <div className="space-y-6" data-testid="fin-dashboard">
      <PolicyNotice />
      <Card>
        <CardContent className="flex flex-wrap items-center gap-x-6 gap-y-2 p-5 text-sm">
          <span className="flex items-center gap-2 font-semibold"><Building2 className="size-4 text-primary" />{L(d.organization.name)}</span>
          {d.organization.is_demo && <Badge variant="gold">{t.common.demo}</Badge>}
          <span className="text-muted">{t.fin.license}:</span>
          <Badge variant={d.license.active ? "success" : "danger"}>
            {d.license.active ? fmt(t.fin.licActive, { d: date(d.license.current_period_end) }) : t.fin.licInactive}
          </Badge>
          {d.license.seats && <span className="text-muted">{fmt(t.fin.seats, { n: d.license.seats })}</span>}
        </CardContent>
      </Card>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {(["active_profiles", "expiring_soon", "open_requests", "answered_requests"] as const).map((k) => (
          <div key={k} className="rounded-2xl border border-border bg-card p-4" data-testid={`fin-count-${k}`}>
            <p className="text-xs text-muted">{t.fin.counts[k]}</p>
            <p className="mt-1 font-display text-2xl font-semibold tabular">{d.counts[k]}</p>
          </div>
        ))}
      </div>
      <Card>
        <CardHeader><CardTitle className="flex items-center gap-2"><FileText className="size-5 text-primary" />{t.fin.profiles}</CardTitle></CardHeader>
        <CardContent>
          {d.profiles.length === 0 ? <p className="text-sm text-muted" data-testid="fin-no-profiles">{t.fin.noProfiles}</p> : (
            <ul className="grid gap-3 md:grid-cols-2" data-testid="fin-profiles">
              {d.profiles.map((p) => (
                <li key={p.grant_id} className="flex flex-col gap-3 rounded-2xl border border-border p-4">
                  <div className="flex items-start gap-2">
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-display font-semibold text-brand">{p.business.name}</p>
                      <p className="text-xs text-muted">{m.categories[p.business.sector] ?? p.business.sector} · {m.wilayats[p.business.wilayat] ?? p.business.wilayat}</p>
                    </div>
                    {p.is_demo && <Badge variant="gold">{t.common.demo}</Badge>}
                    <Badge variant="outline">{t.common.notAudited}</Badge>
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-sm">
                    <div className="rounded-xl bg-muted-bg/60 px-3 py-2"><p className="text-xs text-muted">{t.fin.avgRevenue}</p>
                      <p className="font-semibold">{p.average_monthly_revenue_baisa == null ? "—" : <Money baisa={p.average_monthly_revenue_baisa} />}</p></div>
                    <div className="rounded-xl bg-muted-bg/60 px-3 py-2"><p className="text-xs text-muted">{t.fin.health}</p>
                      <p className="font-semibold tabular">{p.health?.score ?? "—"}</p></div>
                  </div>
                  <p className="text-xs text-muted">{t.fin.sharedSections}: {p.sections.map((s) => t.sections[s]).join(" · ")}</p>
                  {p.purpose && <p className="text-xs"><span className="text-muted">{t.fin.purpose}: </span>{p.purpose}</p>}
                  <div className="flex items-center gap-2">
                    <span className="flex items-center gap-1 text-xs text-muted"><CalendarClock className="size-3.5" />{fmt(t.fin.expires, { d: date(p.expires_at, true) })}</span>
                    <Button asChild size="sm" className="ms-auto"><Link href={`/financier/profiles/${p.grant_id}`} data-testid="fin-open">{t.fin.open}</Link></Button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader><CardTitle className="flex items-center gap-2"><Inbox className="size-5 text-primary" />{t.fin.requests}</CardTitle></CardHeader>
        <CardContent>
          {d.requests.length === 0 ? <p className="text-sm text-muted">{t.fin.noRequests}</p> : (
            <ul className="divide-y divide-border">
              {d.requests.map((r) => (
                <li key={r.id} className="flex flex-wrap items-center gap-2 py-3 text-sm">
                  <span className="font-medium">{r.business_name}</span>
                  {r.items.map((i) => <Badge key={i} variant="outline">{t.req.items[i] ?? i}</Badge>)}
                  <Badge variant={r.status === "open" ? "gold" : r.status === "answered" ? "success" : "neutral"}>{t.req.status[r.status]}</Badge>
                  <span className="ms-auto text-xs text-muted">{date(r.created_at, true)}</span>
                  {r.response && <p className="basis-full rounded-xl bg-muted-bg/60 px-3 py-2">{r.response}</p>}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
