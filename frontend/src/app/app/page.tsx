"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Bot, Calculator, CircleDollarSign, FileBarChart2, Mic, PackagePlus, Plus, Receipt, Send, Wallet } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/misc";
import { Money } from "@/components/ui/money";
import { StatusBadge } from "@/components/dashboard/status";
import { BusinessLogo } from "@/components/business/business-logo";
import { useAuth } from "@/components/auth/auth-provider";
import { useI18n } from "@/lib/i18n";
import { api } from "@/lib/api";
import { formatBaisa } from "@/lib/money";
import { useBiz, type Dashboard as Dash } from "@/lib/finance";
import { useF } from "@/messages/finance";
import { BarList, Kpi, PeriodFilter, periodQuery, usePeriod } from "@/components/finance/ui";
import { CashTrendChart, MonthlyChart } from "@/components/finance/charts";

export default function Dashboard() {
  const { m, locale } = useI18n();
  const { f, fmt } = useF();
  const { user } = useAuth();
  const { base, business: biz } = useBiz();
  const [period, setPeriod] = usePeriod("month");
  const q = useQuery({
    queryKey: ["dashboard", base, period], enabled: !!base, placeholderData: (prev) => prev,
    queryFn: () => api<Dash>(`${base}/dashboard?${periodQuery(period)}`),
  });
  const d = q.data;
  const hour = Number(new Intl.DateTimeFormat("en", { hour: "numeric", hourCycle: "h23", timeZone: "Asia/Muscat" }).format(new Date()));
  const greeting = hour < 12 ? m.dashboard.morning : m.dashboard.evening;
  const firstName = user?.full_name.replace(/\(.*?\)/g, "").trim();

  const quick = [
    { label: m.dashboard.quick.sale, icon: CircleDollarSign, href: "/app/transactions/new?type=sale" },
    { label: m.dashboard.quick.expense, icon: Receipt, href: "/app/transactions/new?type=expense" },
    { label: m.dashboard.quick.product, icon: PackagePlus, href: "/app/products?new=1" },
    { label: m.nav.pricing, icon: Calculator, href: "/app/pricing" },
    { label: f.types.customer_payment, icon: Wallet, href: "/app/transactions/new?type=customer_payment" },
    { label: m.dashboard.quick.report, icon: FileBarChart2, href: "/app/reports" },
  ];

  return (
    <div className="space-y-6">
      <section className="flex flex-wrap items-end justify-between gap-4 animate-fade-up">
        <div className="flex items-center gap-4">
          {biz && <BusinessLogo businessId={biz.id} name={biz.name} version={biz.logo_version}
            className="size-16 rounded-2xl text-xl shadow-sm md:size-20" />}
          <div>
          <h1 className="text-2xl font-bold text-brand md:text-3xl" data-testid="welcome">{greeting}{locale === "ar" ? "،" : ","} {firstName} 👋</h1>
          <p className="mt-1 text-muted">{biz?.name}{biz?.is_demo && <Badge variant="gold" className="ms-2">{m.common.demoData}</Badge>}</p>
          </div>
        </div>
        <Button asChild><Link href="/app/transactions/new"><Plus />{f.dash.newTxn}</Link></Button>
      </section>

      {/* Financial overview — computed from database records */}
      <section aria-labelledby="fin-title" className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 id="fin-title" className="text-lg font-semibold">{f.dash.title}</h2>
            <p className="text-xs text-muted">{f.dash.sub}</p>
          </div>
          <PeriodFilter value={period} onChange={setPeriod} />
        </div>

        {!d ? (
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">{Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-24" />)}</div>
        ) : !d.has_data ? (
          <Card className="border-dashed" data-testid="dashboard-empty">
            <CardContent className="flex flex-col items-center gap-3 py-10 text-center">
              <Receipt className="size-10 text-primary" aria-hidden />
              <p className="font-semibold">{f.dash.empty}</p>
              <p className="text-sm text-muted">{f.dash.emptySub}</p>
              <Button asChild><Link href="/app/transactions/new?type=sale"><Plus />{m.dashboard.quick.sale}</Link></Button>
            </CardContent>
          </Card>
        ) : (
          <>
            <p className="text-xs text-muted" data-testid="period-range"><bdi dir="ltr">{d.period.from} → {d.period.to}</bdi> · {d.transactions_count} {f.tx.title}</p>
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4" data-testid="kpis">
              <Kpi testId="kpi-sales" label={f.dash.kpi.gross_sales} baisa={d.pnl.gross_sales} growth={d.growth.gross_sales_pct} />
              <Kpi testId="kpi-revenue" label={f.dash.kpi.total_revenue} baisa={d.pnl.total_revenue} growth={d.growth.revenue_pct} hint={f.dash.hints.revenue} />
              <Kpi testId="kpi-expenses" label={f.dash.kpi.expenses} baisa={d.pnl.expenses} growth={d.growth.expenses_pct} invert />
              <Kpi testId="kpi-net" label={f.dash.kpi.net_profit} baisa={d.pnl.net_profit} growth={d.growth.net_profit_pct} tone="brand" />
              <Kpi testId="kpi-gross" label={f.dash.kpi.gross_profit} baisa={d.pnl.gross_profit} hint={`${f.dash.kpi.cogs}: ${formatBaisa(d.pnl.cogs, locale)}`} />
              <Kpi testId="kpi-margin" label={f.dash.kpi.margin} pct={d.pnl.net_margin_pct} hint={f.dash.hints.margin} />
              <Kpi testId="kpi-cash" label={f.dash.kpi.cash_balance} baisa={d.position.cash_balance} hint={f.dash.hints.cash} tone="brand" />
              <Kpi testId="kpi-receivables" label={f.dash.kpi.receivables} baisa={d.position.receivables} hint={f.dash.hints.receivables} />
            </div>
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <Kpi testId="kpi-cash-in" label={f.dash.kpi.cash_in} baisa={d.cash_flow.cash_in_baisa} />
              <Kpi testId="kpi-cash-out" label={f.dash.kpi.cash_out} baisa={d.cash_flow.cash_out_baisa} />
              <Kpi testId="kpi-payables" label={f.dash.kpi.payables} baisa={d.position.payables} />
              <Kpi testId="kpi-growth" label={f.dash.growth} pct={d.growth.monthly_revenue_pct} hint={d.monthly[d.monthly.length - 1]?.month} />
            </div>
            {d.data_quality.sales_without_cost_pct && Number(d.data_quality.sales_without_cost_pct) >= 5 && (
              <p className="flex items-start gap-2 rounded-xl bg-warning-bg px-3 py-2 text-sm text-warning">
                <AlertTriangle className="mt-0.5 size-4 shrink-0" />{fmt(f.dash.costWarning, { pct: d.data_quality.sales_without_cost_pct })}
              </p>
            )}

            <div className="grid gap-4 lg:grid-cols-2">
              <Card>
                <CardHeader><CardTitle>{f.dash.monthly}</CardTitle><CardDescription>{f.dash.monthlySub}</CardDescription></CardHeader>
                <CardContent><MonthlyChart data={d.monthly} /></CardContent>
              </Card>
              <Card>
                <CardHeader><CardTitle>{f.dash.cashTrend}</CardTitle><CardDescription>{f.dash.cashTrendSub}</CardDescription></CardHeader>
                <CardContent><CashTrendChart data={d.trend} bucket={d.trend_bucket} /></CardContent>
              </Card>
            </div>

            <div className="grid gap-4 lg:grid-cols-3">
              <Card>
                <CardHeader><CardTitle>{f.dash.bestSelling}</CardTitle></CardHeader>
                <CardContent>
                  <BarList empty={f.dash.noData} rows={d.best_selling.map((s) => ({
                    key: s.product_id ?? s.name, value: s.revenue_baisa,
                    label: <>{s.name} <span className="text-xs text-muted">· {Number(s.quantity_sold)} {f.dash.sold}</span></>,
                  }))} />
                </CardContent>
              </Card>
              <Card>
                <CardHeader><CardTitle>{f.dash.mostProfitable}</CardTitle></CardHeader>
                <CardContent>
                  <BarList empty={f.dash.noData} rows={d.most_profitable.map((s) => ({
                    key: s.product_id ?? s.name, value: s.profit_baisa,
                    label: <>{s.name} {s.margin_pct && <span className="text-xs text-muted">· <bdi dir="ltr">{s.margin_pct}%</bdi></span>}</>,
                  }))} />
                </CardContent>
              </Card>
              <Card>
                <CardHeader><CardTitle>{f.dash.expenseCats}</CardTitle></CardHeader>
                <CardContent>
                  <BarList empty={f.dash.noData} rows={d.expense_categories.slice(0, 6).map((c) => ({
                    key: c.category_id ?? "none", value: c.total_baisa,
                    label: <>{locale === "ar" ? c.name_ar : c.name_en} <span className="text-xs text-muted">· <bdi dir="ltr">{c.share_pct}%</bdi></span></>,
                  }))} />
                </CardContent>
              </Card>
            </div>

            <div className="grid gap-4 lg:grid-cols-3">
              <Card>
                <CardHeader><CardTitle>{f.dash.aging}</CardTitle></CardHeader>
                <CardContent>
                  <BarList empty={f.dash.noData} rows={d.receivables_aging.filter((a) => a.amount_baisa > 0).map((a) => ({
                    key: a.bucket, value: a.amount_baisa, label: f.dash.agingBuckets[a.bucket],
                  }))} />
                </CardContent>
              </Card>
              <Card>
                <CardHeader><CardTitle>{f.dash.debtors}</CardTitle></CardHeader>
                <CardContent>
                  <BarList empty={f.common.none} rows={d.top_debtors.map((p) => ({
                    key: p.party_id, value: p.amount_baisa,
                    label: <Link className="hover:text-primary hover:underline" href={`/app/parties/${p.party_id}`}>{p.name}</Link>,
                  }))} />
                </CardContent>
              </Card>
              <Card>
                <CardHeader><CardTitle>{f.dash.creditors}</CardTitle></CardHeader>
                <CardContent>
                  <BarList empty={f.common.none} rows={d.top_creditors.map((p) => ({
                    key: p.party_id, value: p.amount_baisa,
                    label: <Link className="hover:text-primary hover:underline" href={`/app/parties/${p.party_id}`}>{p.name}</Link>,
                  }))} />
                </CardContent>
              </Card>
            </div>
          </>
        )}
      </section>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card>
          <CardHeader><CardTitle>{f.dash.quick}</CardTitle></CardHeader>
          <CardContent className="grid grid-cols-2 gap-2" data-testid="quick-actions">
            {quick.map(({ label, icon: Icon, href }) => (
              <Button key={href} variant="secondary" asChild className="h-auto flex-col gap-1.5 py-3 text-center">
                <Link href={href}><Icon className="!size-5 text-primary" />{label}</Link>
              </Button>
            ))}
          </CardContent>
        </Card>

        <Card className="lg:col-span-1">
          <CardHeader className="flex-row items-start justify-between">
            <div><CardTitle>{m.dashboard.summaryTitle}</CardTitle><CardDescription>{m.dashboard.fromOnboarding}</CardDescription></div>
          </CardHeader>
          <CardContent>
            {!biz ? <Skeleton className="h-24" /> : (
              <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-2" data-testid="business-summary">
                <Item label={m.dashboard.category}>{m.categories[biz.category]}</Item>
                <Item label={m.dashboard.wilayat}>{m.wilayats[biz.wilayat]}</Item>
                <Item label={m.dashboard.payments}>
                  <span className="flex flex-wrap gap-1">{biz.profile?.payment_methods.map((p) => <Badge key={p} variant="brand">{m.payments[p]}</Badge>)}</span>
                </Item>
                <Item label={m.dashboard.fixedExpenses}>
                  {biz.profile?.fixed_expenses.length ? <Money baisa={biz.profile.fixed_expenses_total_baisa} /> : m.dashboard.noFixed}
                </Item>
              </dl>
            )}
          </CardContent>
        </Card>

        <AssistantCard />
      </div>
    </div>
  );
}

/** Quick entry to the assistant: the question is sent on the assistant page (nothing is saved without confirmation). */
function AssistantCard() {
  const { m } = useI18n();
  const router = useRouter();
  const [q, setQ] = React.useState("");
  const go = (text: string) => router.push(text.trim() ? `/app/assistant?q=${encodeURIComponent(text.trim())}` : "/app/assistant");
  return (
    <Card className="relative overflow-hidden bg-gradient-to-b from-mint/70 to-card" data-testid="assistant-card">
      <CardHeader className="flex-row items-start justify-between">
        <span className="grid size-11 place-items-center rounded-xl bg-primary text-primary-fg"><Bot className="size-5" /></span>
        <StatusBadge phase={null} />
      </CardHeader>
      <CardContent className="space-y-3">
        <CardTitle className="text-lg">{m.dashboard.assistantTitle}</CardTitle>
        <p className="text-sm text-muted">{m.dashboard.assistantSub}</p>
        <form className="flex items-center gap-2 rounded-xl border border-border bg-card p-1.5" onSubmit={(e) => { e.preventDefault(); go(q); }}>
          <Link href="/app/assistant" className="grid size-9 place-items-center rounded-lg bg-mint text-primary" aria-label={m.dashboard.assistantTitle}><Mic className="size-4" /></Link>
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={m.dashboard.assistantPlaceholder} dir="auto"
            className="min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-muted" data-testid="assistant-card-input" maxLength={1000} />
          <button type="submit" className="grid size-9 place-items-center rounded-lg bg-primary text-primary-fg" aria-label="send" data-testid="assistant-card-send">
            <Send className="size-4 rtl:-scale-x-100" />
          </button>
        </form>
      </CardContent>
    </Card>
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
