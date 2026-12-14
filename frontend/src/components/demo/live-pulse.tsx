"use client";
import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Activity, ArrowUpRight } from "lucide-react";
import { Money } from "@/components/ui/money";
import { Skeleton } from "@/components/ui/misc";
import { api } from "@/lib/api";
import { useBiz, type Dashboard } from "@/lib/finance";
import { cn } from "@/lib/utils";
import { useDemoText } from "@/messages/demo";

/** This month's key figures next to the chat. Refetched from the ledger after every confirmed transaction (the
 *  assistant invalidates queries), so the change is visible immediately; the delta is the real difference. */
export function LivePulse() {
  const { d } = useDemoText();
  const { base } = useBiz();
  const q = useQuery({
    queryKey: ["dashboard", base, "pulse"], enabled: !!base,
    queryFn: () => api<Dashboard>(`${base}/dashboard?period=month`),
  });
  const v = q.data;
  return (
    <div className="rounded-2xl border border-border bg-card p-4 shadow-sm" data-testid="live-pulse">
      <div className="mb-3 flex items-center gap-2">
        <span className="relative grid size-7 place-items-center rounded-lg bg-mint text-primary">
          <Activity className="size-4" />
          {q.isFetching && <span className="absolute -end-0.5 -top-0.5 size-2 animate-ping rounded-full bg-primary" />}
        </span>
        <div>
          <p className="font-display text-sm font-semibold text-brand">{d.pulse.title}</p>
          <p className="text-[11px] text-muted">{d.pulse.sub}</p>
        </div>
        <Link href="/app" className="ms-auto text-muted hover:text-primary" aria-label="dashboard"><ArrowUpRight className="size-4 rtl:-scale-x-100" /></Link>
      </div>
      {!v ? <div className="space-y-2"><Skeleton className="h-9" /><Skeleton className="h-9" /><Skeleton className="h-9" /></div> : (
        <dl className="space-y-1.5">
          <Row label={d.pulse.sales} value={v.pnl.gross_sales} testId="pulse-sales" />
          <Row label={d.pulse.net} value={v.pnl.net_profit} testId="pulse-net" />
          <Row label={d.pulse.cash} value={v.position.cash_balance} testId="pulse-cash" />
        </dl>
      )}
    </div>
  );
}

function Row({ label, value, testId }: { label: string; value: number; testId: string }) {
  const prev = React.useRef<number | null>(null);
  const [delta, setDelta] = React.useState<number | null>(null);
  React.useEffect(() => {
    if (prev.current !== null && prev.current !== value) {
      setDelta(value - prev.current);
      const t = window.setTimeout(() => setDelta(null), 6000);
      prev.current = value;
      return () => window.clearTimeout(t);
    }
    prev.current = value;
  }, [value]);
  return (
    <div className={cn("flex items-center justify-between gap-2 rounded-lg px-2 py-1.5 transition-colors duration-700", delta !== null && "bg-mint")}
      data-testid={testId} data-changed={delta !== null ? "true" : undefined}>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="flex items-center gap-1.5 text-sm font-semibold tabular-nums">
        {delta !== null && (
          <span className={cn("animate-fade-up rounded-full px-1.5 text-[11px]", delta > 0 ? "bg-success-bg text-success" : "bg-danger-bg text-danger")} data-testid={`${testId}-delta`}>
            <bdi dir="ltr">{delta > 0 ? "+" : "−"}<Money baisa={Math.abs(delta)} /></bdi>
          </span>
        )}
        <Money baisa={value} />
      </dd>
    </div>
  );
}
