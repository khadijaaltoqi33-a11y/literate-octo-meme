"use client";
/* eslint-disable @typescript-eslint/no-explicit-any -- cards are server-shaped JSON rendered per kind */
// Phase 4 assistant cards: business status, profit drivers, expense reduction, price review, liquidity, cash forecast.
// Every figure comes from a deterministic tool on the server; these components only lay it out.
import * as React from "react";
import Link from "next/link";
import { CheckCircle2, Droplets, HeartPulse, Scissors, Tag, TrendingDown, TrendingUp } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Money } from "@/components/ui/money";
import { Growth } from "@/components/finance/ui";
import { formatBaisa } from "@/lib/money";
import { safeLink } from "@/lib/intel";
import { cn } from "@/lib/utils";
import { useIntelT } from "@/messages/intel";

const n = (v: unknown) => Number(v ?? 0);

function Shell({ title, icon, children, testId }: { title: React.ReactNode; icon?: React.ReactNode; children: React.ReactNode; testId: string }) {
  return (
    <div data-testid={testId} className="mt-2 rounded-2xl border border-border bg-card p-4 shadow-sm">
      <p className="mb-3 flex items-center gap-2 font-display text-sm font-semibold text-brand">{icon}{title}</p>
      {children}
    </div>
  );
}
function Row({ label, children, strong }: { label: React.ReactNode; children: React.ReactNode; strong?: boolean }) {
  return (
    <div className="flex items-center justify-between gap-3 border-b border-border/60 py-1.5 text-sm last:border-0">
      <span className="min-w-0 text-muted">{label}</span>
      <span className={cn("shrink-0 text-end", strong && "font-bold text-brand")}>{children}</span>
    </div>
  );
}
function Signed({ baisa }: { baisa: number }) {
  return <Money baisa={baisa} className={cn("font-medium", baisa > 0 ? "text-success" : baisa < 0 ? "text-danger" : "")} />;
}

export function IntelCard({ c }: { c: Record<string, any> }) {
  const { t, fmt, locale } = useIntelT();
  const name = (x: any) => (locale === "ar" ? x.name_ar : x.name_en) ?? x.name;
  switch (c.kind) {
    case "status": {
      const g = c.growth ?? {};
      return (
        <Shell testId="card-status" title={t.card.status} icon={<HeartPulse className="size-4" />}>
          <Row label={<>{t.rec.ev.revenue_baisa} <Growth pct={g.revenue_pct ?? null} /></>}><Money baisa={n(c.revenue_baisa)} /></Row>
          <Row label={<>{t.rec.ev.expenses_baisa} <Growth pct={g.expenses_pct ?? null} invert /></>}><Money baisa={n(c.expenses_baisa)} /></Row>
          <Row label={<>{t.rec.ev.net_profit_baisa} <Growth pct={g.net_profit_pct ?? null} /></>} strong><Money baisa={n(c.net_profit_baisa)} /></Row>
          <Row label={t.rec.ev.cash_baisa}><Money baisa={n(c.cash_balance_baisa)} /></Row>
          <Row label={t.rec.ev.receivables_baisa}><Money baisa={n(c.receivables_baisa)} /></Row>
          <Row label={t.card.health}>
            {c.health?.score != null ? <b className="tabular">{c.health.score}/100</b> : <span className="text-xs text-muted">{t.hl.insufficient}</span>}
          </Row>
          {c.alerts?.length > 0 && (
            <div className="mt-2">
              <p className="mb-1 text-xs font-semibold text-muted">{t.card.alerts}</p>
              <ul className="space-y-1">
                {c.alerts.map((a: any) => (
                  <li key={a.id}><Link href={`/app/insights?rec=${a.id}`} className="text-sm text-primary hover:underline">{a.title?.[locale]?.title ?? a.code}</Link></li>
                ))}
              </ul>
            </div>
          )}
          <p className="mt-2 text-xs text-muted"><bdi className="tabular">{c.period?.from} → {c.period?.to}</bdi> · {t.card.vsPrev} <bdi className="tabular">{c.previous_period?.from} → {c.previous_period?.to}</bdi></p>
        </Shell>
      );
    }
    case "profit_drivers": {
      const v = c.verdict as string;
      return (
        <Shell testId="card-profit-drivers" title={t.card.drivers} icon={v === "down" ? <TrendingDown className="size-4" /> : <TrendingUp className="size-4" />}>
          <p className={cn("mb-2 text-sm font-semibold", v === "down" ? "text-danger" : v === "up" ? "text-success" : "text-muted")} data-testid="drivers-verdict">
            {fmt(t.card.verdict[v] ?? v, { v: formatBaisa(Math.abs(n(c.change_baisa)), locale) })}
          </p>
          <Row label={t.rec.ev.previous_net_profit_baisa}><Money baisa={n(c.previous_net_profit_baisa)} /></Row>
          <Row label={t.rec.ev.net_profit_baisa} strong><Money baisa={n(c.net_profit_baisa)} /></Row>
          {v !== "no_previous" && (c.drivers as any[]).map((d, i) => (
            <Row key={i} label={d.code === "expense" ? name(d) : t.card.driver[d.code] ?? d.code}><Signed baisa={n(d.effect_baisa)} /></Row>
          ))}
          {c.identity_check && <p className="mt-2 flex items-center gap-1 text-xs text-muted"><CheckCircle2 className="size-3.5 text-success" />{t.card.identity}</p>}
          {c.products?.length > 0 && (
            <>
              <p className="mb-1 mt-3 text-xs font-semibold text-muted">{t.card.productsChanged}</p>
              {(c.products as any[]).map((p) => <Row key={p.name} label={p.name}><Signed baisa={n(p.change_baisa)} /></Row>)}
            </>
          )}
        </Shell>
      );
    }
    case "expense_reduction":
      return (
        <Shell testId="card-expense-reduction" title={t.card.reduce} icon={<Scissors className="size-4" />}>
          {c.status === "insufficient" ? <p className="text-sm text-muted">{t.card.insufficient}</p>
            : c.status === "no_expenses" ? <p className="text-sm text-muted">{t.card.noExpenses}</p> : (
              <>
                <p className="mb-1 text-xs text-muted">{fmt(t.card.monthlyAvg, { n: c.months_used })}</p>
                {(c.categories as any[]).map((x) => (
                  <Row key={x.category_key} label={<>{name(x)} <span className="text-xs">({x.share_pct}%)</span></>}>
                    <Money baisa={n(x.monthly_avg_baisa)} />
                  </Row>
                ))}
                <Row label={t.card.opexShare}><bdi dir="ltr" className="tabular">{c.opex_to_revenue_pct ?? "—"}%</bdi></Row>
                {c.rising?.length > 0 && (
                  <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs">
                    <span className="text-muted">{t.card.rising}:</span>
                    {(c.rising as any[]).map((x) => <Badge key={x.category_key} variant="warning">{name(x)} <bdi dir="ltr">+{x.growth_pct}%</bdi></Badge>)}
                  </div>
                )}
                {c.scenario && (
                  <p className="mt-3 rounded-lg bg-mint/60 px-3 py-2 text-sm" data-testid="reduce-scenario">
                    {fmt(t.card.scenario, { name: name(c.scenario), p: c.scenario.cut_pct, v: formatBaisa(n(c.scenario.monthly_saving_baisa), locale) })}
                  </p>
                )}
              </>
            )}
        </Shell>
      );
    case "price_review":
      return (
        <Shell testId="card-price-review" title={t.card.price} icon={<Tag className="size-4" />}>
          <p className="mb-1 text-xs text-muted">{fmt(t.card.target, { p: c.target_margin_pct })}</p>
          {(c.products as any[]).map((p) => (
            <div key={p.product_id} className="border-b border-border/60 py-1.5 text-sm last:border-0">
              <div className="flex items-center justify-between gap-2">
                <span className="min-w-0 truncate">{p.name}</span>
                <Badge variant={p.verdict === "ok" ? "success" : p.verdict === "below_cost" ? "danger" : "warning"}>{t.card.pverdict[p.verdict] ?? p.verdict}</Badge>
              </div>
              <div className="mt-0.5 flex flex-wrap justify-between gap-x-3 text-xs text-muted">
                <span>{t.rec.ev.price_baisa}: {p.price_baisa != null ? <Money baisa={n(p.price_baisa)} /> : "—"}</span>
                <span>{t.rec.ev.unit_cost_baisa}: {p.unit_cost_baisa != null ? <Money baisa={n(p.unit_cost_baisa)} /> : "—"}</span>
                {p.margin_pct != null && <span>{t.rec.ev.margin_pct}: <bdi dir="ltr">{p.margin_pct}%</bdi></span>}
                {p.verdict !== "ok" && p.target_price_baisa != null && <span className="font-medium text-foreground">{t.card.suggested}: <Money baisa={n(p.target_price_baisa)} /></span>}
              </div>
            </div>
          ))}
          <p className="mt-3 text-xs text-muted" data-testid="never-auto">{t.card.neverAuto}</p>
          <Button asChild size="sm" variant="ghost" className="mt-1"><Link href={safeLink(c.pricing_link)}>{t.card.openPricing}</Link></Button>
        </Shell>
      );
    case "liquidity": {
      const v = c.verdict as string;
      return (
        <Shell testId="card-liquidity" title={t.card.liquidity} icon={<Droplets className="size-4" />}>
          <Badge variant={v === "ok" ? "success" : v === "watch" ? "warning" : v === "risk" ? "danger" : "neutral"} data-testid="liquidity-verdict">{t.card.lverdict[v] ?? v}</Badge>
          <div className="mt-2">
            <Row label={t.rec.ev.cash_baisa} strong><Money baisa={n(c.cash_balance_baisa)} /></Row>
            <Row label={t.card.avgOut}><Money baisa={n(c.avg_monthly_cash_out_baisa)} /></Row>
            {c.cover_months != null && <Row label={fmt(t.card.cover, { n: c.cover_months })}>&nbsp;</Row>}
            <Row label={t.rec.ev.receivables_baisa}><Money baisa={n(c.receivables_baisa)} /></Row>
            <Row label={fmt(t.card.overdue, { d: c.overdue_days })}><Money baisa={n(c.overdue_receivables_baisa)} /></Row>
            <Row label={t.rec.ev.funding_need_baisa}><Money baisa={n(c.funding_need_baisa)} /></Row>
          </div>
          <Button asChild size="sm" variant="ghost" className="mt-2"><Link href="/app/cashflow">{t.card.openForecast}</Link></Button>
        </Shell>
      );
    }
    case "forecast":
      return (
        <Shell testId="card-forecast" title={t.card.forecast} icon={<TrendingUp className="size-4" />}>
          {c.status !== "ok" ? <p className="text-sm text-muted">{fmt(t.card.insufficientFc, { n: c.months_used, min: c.min_months })}</p> : (
            <>
              <Row label={t.rec.ev.cash_now_baisa}><Money baisa={n(c.cash_now_baisa)} /></Row>
              <Row label={fmt(t.card.nextMonth, { m: c.next_month })} strong><Money baisa={n(c.projected_cash_baisa)} /></Row>
              <Row label={t.card.range}><span><Money baisa={n(c.low_baisa)} /> – <Money baisa={n(c.high_baisa)} /></span></Row>
              {c.wape_in_pct != null && <Row label={t.card.error}><bdi dir="ltr" className="tabular">{c.wape_in_pct}% / {c.wape_out_pct ?? "—"}%</bdi></Row>}
              {c.shortfall !== "none" && (() => {
                const at = (c.path as any[]).find((p) => p.month === c.shortfall_month);
                const v = at ? formatBaisa(n(c.shortfall === "likely" ? at.balance : at.pessimistic), locale) : "";
                return <p className="mt-2 rounded-lg bg-warning-bg px-3 py-2 text-xs text-warning">{fmt(t.fc.cash[c.shortfall as "possible" | "likely"], { m: c.shortfall_month, v })}</p>;
              })()}
            </>
          )}
          <Button asChild size="sm" variant="ghost" className="mt-2"><Link href="/app/cashflow">{t.card.openForecast}</Link></Button>
        </Shell>
      );
    default:
      return null;
  }
}
