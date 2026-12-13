"use client";
import Link from "next/link";
import { ArrowUpLeft, Bot, CircleDollarSign, FilePlus2, Mic, PackagePlus, Receipt, Send } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/misc";
import { StatusBadge } from "@/components/dashboard/status";
import { useAuth } from "@/components/auth/auth-provider";
import { useCurrentBusiness } from "@/lib/use-business";
import { useI18n } from "@/lib/i18n";
import { Money } from "@/components/ui/money";
import { NAV } from "@/lib/nav";

export default function Dashboard() {
  const { m, t, locale } = useI18n();
  const { user } = useAuth();
  const { data: biz, isLoading } = useCurrentBusiness();
  const hour = Number(new Intl.DateTimeFormat("en", { hour: "numeric", hourCycle: "h23", timeZone: "Asia/Muscat" }).format(new Date()));
  const greeting = hour < 12 ? m.dashboard.morning : m.dashboard.evening;
  const firstName = user?.full_name.replace(/\(.*?\)/g, "").trim();

  const kpis = [m.dashboard.kpi.sales, m.dashboard.kpi.cash, m.dashboard.kpi.receivables, m.dashboard.kpi.profit];
  const quick = [
    { label: m.dashboard.quick.sale, icon: CircleDollarSign, phase: 2 },
    { label: m.dashboard.quick.expense, icon: Receipt, phase: 2 },
    { label: m.dashboard.quick.product, icon: PackagePlus, phase: 2 },
    { label: m.dashboard.quick.report, icon: FilePlus2, phase: 4 },
  ];

  return (
    <div className="space-y-6">
      {/* Welcome */}
      <section className="flex flex-wrap items-end justify-between gap-4 animate-fade-up">
        <div>
          <h1 className="text-2xl font-bold text-brand md:text-3xl" data-testid="welcome">{greeting}{locale === "ar" ? "،" : ","} {firstName} 👋</h1>
          <p className="mt-1 text-muted">{m.dashboard.welcomeSub}</p>
        </div>
        <div className="flex items-center gap-2 text-xs text-muted" aria-label="legend">
          <StatusBadge phase={null} /><span>=</span><span>{m.dashboard.legendReady}</span>
          <span className="mx-1 text-border">|</span>
          <StatusBadge phase={2} /><span>=</span><span>{m.dashboard.legendSoon}</span>
        </div>
      </section>

      <div className="grid gap-6 lg:grid-cols-3">
        {/* Business summary — real data */}
        <Card className="lg:col-span-2">
          <CardHeader className="flex-row items-start justify-between">
            <div>
              <CardTitle>{m.dashboard.summaryTitle}</CardTitle>
              <CardDescription>{m.dashboard.fromOnboarding}</CardDescription>
            </div>
            <div className="flex gap-1.5">{biz?.is_demo && <Badge variant="gold">{m.common.demoData}</Badge>}<StatusBadge phase={null} /></div>
          </CardHeader>
          <CardContent>
            {isLoading || !biz ? (
              <div className="grid gap-3 sm:grid-cols-2">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-14" />)}</div>
            ) : (
              <dl className="grid gap-x-6 gap-y-4 sm:grid-cols-2" data-testid="business-summary">
                <Item label={m.dashboard.category}>{m.categories[biz.category]}</Item>
                <Item label={m.dashboard.wilayat}>{m.wilayats[biz.wilayat]}</Item>
                <Item label={m.dashboard.recording}>{m.recording[biz.profile?.recording_method ?? ""] ?? "—"}</Item>
                <Item label={m.dashboard.payments}>
                  <span className="flex flex-wrap gap-1">{biz.profile?.payment_methods.map((p) => <Badge key={p} variant="brand">{m.payments[p]}</Badge>)}</span>
                </Item>
                <Item label={m.dashboard.fixedExpenses} className="sm:col-span-2">
                  {biz.profile?.fixed_expenses.length ? (
                    <div className="flex flex-wrap items-center gap-2">
                      {biz.profile.fixed_expenses.map((f) => (
                        <span key={f.label} className="rounded-lg bg-muted-bg px-2.5 py-1 text-sm">
                          {f.label}: <Money baisa={f.monthly_baisa} className="font-medium" />
                        </span>
                      ))}
                      <span className="text-sm font-semibold">
                        = <Money baisa={biz.profile.fixed_expenses_total_baisa} />
                      </span>
                    </div>
                  ) : m.dashboard.noFixed}
                </Item>
              </dl>
            )}
          </CardContent>
        </Card>

        {/* AI assistant entry point — not implemented yet */}
        <Card className="relative overflow-hidden border-dashed bg-gradient-to-b from-mint/70 to-card">
          <CardHeader className="flex-row items-start justify-between">
            <span className="grid size-11 place-items-center rounded-xl bg-primary text-primary-fg"><Bot className="size-5" /></span>
            <StatusBadge phase={3} />
          </CardHeader>
          <CardContent className="space-y-3">
            <CardTitle className="text-lg">{m.dashboard.assistantTitle}</CardTitle>
            <p className="text-sm text-muted">{m.dashboard.assistantSub}</p>
            <div className="flex items-center gap-2 rounded-xl border border-border bg-card p-1.5 opacity-70" aria-disabled>
              <span className="grid size-9 place-items-center rounded-lg bg-muted-bg text-muted"><Mic className="size-4" /></span>
              <span className="flex-1 truncate text-sm text-muted">{m.dashboard.assistantPlaceholder}</span>
              <span className="grid size-9 place-items-center rounded-lg bg-muted-bg text-muted"><Send className="size-4 rtl:-scale-x-100" /></span>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Financial overview — placeholders, no fake numbers */}
      <section aria-labelledby="fin-title">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 id="fin-title" className="text-lg font-semibold">{m.dashboard.financeTitle}</h2>
          <StatusBadge phase={2} />
        </div>
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4" data-testid="kpi-placeholders">
          {kpis.map((k) => (
            <div key={k} className="rounded-2xl border border-dashed border-border bg-card/60 p-4">
              <p className="text-xs text-muted">{k}</p>
              <p className="mt-1 font-display text-2xl font-semibold text-muted/50" aria-label={m.common.comingSoon}>—</p>
            </div>
          ))}
        </div>
        <p className="mt-2 text-xs text-muted">{m.dashboard.financeNote}</p>
      </section>

      <div className="grid gap-6 lg:grid-cols-3">
        {/* Quick actions — disabled until Phase 2 */}
        <Card>
          <CardHeader><CardTitle>{m.dashboard.quickTitle}</CardTitle></CardHeader>
          <CardContent className="grid grid-cols-2 gap-2">
            {quick.map(({ label, icon: Icon, phase }) => (
              <Button key={label} variant="secondary" disabled className="h-auto flex-col gap-1.5 py-3" title={t("modules.soonNote", { phase: t("common.phase", { n: phase }) })}>
                <Icon className="!size-5" />{label}
                <span className="text-[0.68rem] font-normal text-muted">{t("common.phase", { n: phase })}</span>
              </Button>
            ))}
          </CardContent>
        </Card>

        {/* Modules */}
        <Card className="lg:col-span-2">
          <CardHeader><CardTitle>{m.dashboard.modulesTitle}</CardTitle></CardHeader>
          <CardContent className="grid gap-2 sm:grid-cols-2">
            {NAV.filter((n) => n.key !== "dashboard").map((n) => (
              <Link key={n.key} href={n.href}
                className="group flex min-h-14 items-center gap-3 rounded-xl border border-border px-3 transition-colors hover:border-primary/50 hover:bg-mint/40">
                <n.icon className="size-5 text-primary" aria-hidden />
                <span className="flex-1 text-sm font-medium">{m.nav[n.key]}</span>
                <StatusBadge phase={n.phase} />
                <ArrowUpLeft className="size-4 text-muted ltr:-scale-x-100" aria-hidden />
              </Link>
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function Item({ label, children, className }: { label: string; children: React.ReactNode; className?: string }) {
  return (
    <div className={className}>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-0.5 font-medium">{children}</dd>
    </div>
  );
}
