"use client";
import * as React from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Building2, Check, CreditCard, Loader2, Sparkles } from "lucide-react";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/misc";
import { Money } from "@/components/ui/money";
import { useErrorText } from "@/components/finance/ui";
import { api } from "@/lib/api";
import { useBiz } from "@/lib/finance";
import { formatBaisa } from "@/lib/money";
import { useFlags, usePlans, useSubscription, type Plan, type SubscriptionOut } from "@/lib/portals";
import { cn } from "@/lib/utils";
import { useP5 } from "@/messages/p5";

export default function SubscriptionPage() {
  const { t, fmt, L, date, locale } = useP5();
  const { id, base, business } = useBiz();
  const qc = useQueryClient();
  const errText = useErrorText();
  const plans = usePlans();
  const sub = useSubscription();
  const flags = useFlags();
  const [cycle, setCycle] = React.useState<"monthly" | "annual">("monthly");
  const [target, setTarget] = React.useState<Plan | null>(null);
  const [ack, setAck] = React.useState(false);
  const isOwner = business?.my_role === "owner";

  const change = useMutation({
    mutationFn: (p: Plan) => api<SubscriptionOut>(`${base}/subscription`, { method: "POST", body: { plan_code: p.code, cycle, confirm_demo: ack } }),
    onSuccess: (s) => {
      qc.setQueryData(["subscription", id], s);
      qc.invalidateQueries();   // entitlements changed: refetch gated views
      setTarget(null); setAck(false);
      toast.success(t.sub.changed);
    },
  });
  const s = sub.data;
  const price = (p: Plan) => (cycle === "monthly" ? p.monthly_price_baisa : p.annual_price_baisa);

  return (
    <div className="space-y-6 animate-fade-up">
      <header>
        <h1 className="flex items-center gap-2 text-2xl font-bold text-brand"><CreditCard className="size-6 text-primary" />{t.sub.title}</h1>
        <p className="mt-1 text-sm text-muted">{t.sub.subtitle}</p>
      </header>
      <Alert variant="warning" data-testid="sub-demo-note">{plans.data ? L(plans.data.note) : t.sub.demo}</Alert>

      {s && (
        <Card data-testid="sub-current">
          <CardContent className="flex flex-wrap items-center gap-3 p-5">
            <Sparkles className="size-5 text-primary" />
            <span className="text-sm text-muted">{t.sub.current}:</span>
            <span className="font-display font-semibold text-brand">{L(plans.data?.plans.find((p) => p.code === s.plan)?.name) || s.plan}</span>
            <Badge variant={s.state === "active" ? "success" : s.state === "trial" ? "gold" : "neutral"}>{t.sub.state[s.state]}</Badge>
            {s.subscription?.demo_mode && <Badge variant="outline">{t.common.demo}</Badge>}
            <span className="ms-auto text-sm text-muted">
              {s.state === "trial" && s.subscription?.trial_ends_at ? fmt(t.sub.trialEnds, { d: date(s.subscription.trial_ends_at) })
                : s.subscription?.current_period_end ? fmt(t.sub.renews, { d: date(s.subscription.current_period_end) }) : null}
            </span>
          </CardContent>
        </Card>
      )}

      <div className="flex justify-center">
        <div className="inline-flex rounded-xl border border-border bg-card p-1" role="radiogroup">
          {(["monthly", "annual"] as const).map((c) => (
            <button key={c} role="radio" aria-checked={cycle === c} onClick={() => setCycle(c)} data-testid={`cycle-${c}`}
              className={cn("min-h-10 rounded-lg px-5 text-sm", cycle === c ? "bg-primary font-semibold text-primary-fg" : "text-muted hover:bg-muted-bg")}>
              {t.sub[c]}
            </button>
          ))}
        </div>
      </div>

      {!plans.data || !s ? <Skeleton className="h-80" /> : (
        <div className="grid gap-4 lg:grid-cols-3">
          {plans.data.plans.map((p) => {
            const current = p.code === s.plan;
            const org = p.audience === "organization";
            return (
              <Card key={p.code} data-testid={`plan-${p.code}`} className={cn("flex flex-col", p.code === "professional" && "border-primary/50 shadow-md", current && "ring-2 ring-primary/40")}>
                <CardContent className="flex flex-1 flex-col gap-4 p-6">
                  <div className="flex items-center gap-2">
                    {org ? <Building2 className="size-5 text-accent-ink" /> : <Sparkles className="size-5 text-primary" />}
                    <h2 className="font-display text-lg font-bold text-brand">{L(p.name)}</h2>
                    {org && <Badge variant="gold">{t.sub.orgOnly}</Badge>}
                  </div>
                  <div>
                    <p className="font-display text-3xl font-bold text-brand">
                      <Money baisa={price(p)} />
                      {price(p) > 0 && <span className="ms-1 text-sm font-normal text-muted">{cycle === "monthly" ? t.sub.perMonth : t.sub.perYear}</span>}
                    </p>
                    {p.prices_illustrative && price(p) > 0 && <Badge variant="outline" className="mt-1">{t.sub.illustrative}</Badge>}
                  </div>
                  <ul className="flex-1 space-y-2 text-sm">
                    {p.features.map((f) => (
                      <li key={f} className="flex items-start gap-2"><Check className="mt-0.5 size-4 shrink-0 text-success" />{L(plans.data.feature_labels[f]) || f}</li>
                    ))}
                  </ul>
                  {org ? <p className="text-xs text-muted">{t.sub.orgNote}</p> : current ? (
                    <Button variant="secondary" disabled>{t.sub.currentBtn}</Button>
                  ) : (
                    <Button onClick={() => { setTarget(p); setAck(false); change.reset(); }} disabled={!isOwner || flags.data?.subscription_demo_checkout === false} data-testid={`choose-${p.code}`}>
                      {t.sub.choose}
                    </Button>
                  )}
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
      {flags.data?.subscription_demo_checkout === false && <Alert variant="info">{t.sub.checkoutOff}</Alert>}

      <Dialog open={!!target} onOpenChange={(o) => !o && setTarget(null)}>
        <DialogContent closeLabel={t.common.close}>
          <DialogHeader>
            <DialogTitle>{t.sub.confirmTitle}</DialogTitle>
            <DialogDescription>
              {target && fmt(t.sub.confirmBody, { plan: L(target.name), cycle: t.sub[cycle], price: formatBaisa(price(target), locale) })}
              {target?.code === "free" && <> {t.sub.downgradeNote}</>}
            </DialogDescription>
          </DialogHeader>
          <label className="flex items-start gap-3 text-sm">
            <input type="checkbox" className="mt-1 size-4 accent-[var(--primary)]" checked={ack} onChange={(e) => setAck(e.target.checked)} data-testid="sub-ack" />
            {t.sub.confirmCheck}
          </label>
          {change.isError && <Alert variant="danger">{errText(change.error)}</Alert>}
          <DialogFooter>
            <Button variant="ghost" onClick={() => setTarget(null)}>{t.common.cancel}</Button>
            <Button onClick={() => target && change.mutate(target)} disabled={!ack || change.isPending} data-testid="sub-confirm">
              {change.isPending && <Loader2 className="size-4 animate-spin" />}{t.sub.confirm}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
