"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Building2, Clock, Landmark, ListChecks, MapPinned, Play, ShieldCheck, Sparkles, WifiOff } from "lucide-react";
import { Logo, LogoFull } from "@/components/brand/logo";
import { BusinessLogo } from "@/components/business/business-logo";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/misc";
import { PreferenceToggles } from "@/components/layout/preference-toggles";
import { useAuth } from "@/components/auth/auth-provider";
import { ApiError } from "@/lib/api";
import { demoSignIn, setTour, startTour, useDemoStatus, type DemoAccount, type OwnerAccount } from "@/lib/demo";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import { useDemoText } from "@/messages/demo";

/** Logos of the fictional demo businesses (static copies of the ones seeded into their accounts). */
const DEMO_LOGO: Record<OwnerAccount, string> = { umsalem: "/demo-logos/umsalem.webp", aisha: "/demo-logos/aisha.webp", maryam: "/demo-logos/maryam.webp" };

export default function DemoPage() {
  const { d, locale } = useDemoText();
  const { m } = useI18n();
  const status = useDemoStatus();
  const { setUser } = useAuth();
  const qc = useQueryClient();
  const router = useRouter();
  const [busy, setBusy] = React.useState<DemoAccount | null>(null);

  async function enter(account: DemoAccount) {
    setBusy(account);
    try {
      const me = await demoSignIn(account);
      qc.clear();
      setUser(me);
      if (account === "financier" || account === "analyst") {   // portals only, no guided tour
        setTour(null);
        router.push(account === "financier" ? "/financier" : "/economy");
        return;
      }
      startTour(account);
      router.push("/app");
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message_for(locale) : String(e));
      setBusy(null);
    }
  }

  const st = status.data;
  return (
    <div className="min-h-dvh bg-[radial-gradient(1200px_500px_at_50%_-120px,var(--color-mint),transparent)]">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-5 py-5">
        <Link href="/" aria-label="DAFTER AI"><Logo /></Link>
        <PreferenceToggles />
      </header>
      <main className="mx-auto max-w-6xl space-y-10 px-5 pb-16" data-testid="demo-page">
        <div className="flex flex-wrap items-center justify-between gap-8">
        <section className="max-w-3xl animate-fade-up">
          <Badge variant="gold" className="mb-4" data-testid="demo-synthetic"><Sparkles />{d.badge}</Badge>
          <h1 className="font-display text-3xl font-bold text-brand md:text-5xl md:leading-[1.3]">{d.page.title}</h1>
          <p className="mt-4 text-lg text-muted">{d.page.lead}</p>
          <div className="mt-4 flex flex-wrap gap-2 text-sm">
            <Badge variant="brand"><Clock />{d.page.time}</Badge>
            <Badge variant="brand"><ListChecks />{d.page.steps}</Badge>
            <Badge variant="outline"><WifiOff />{locale === "ar" ? "بدون واجهات مدفوعة" : "No paid APIs"}</Badge>
          </div>
        </section>
        <LogoFull priority className="hidden w-56 shrink-0 animate-fade-up md:block lg:w-64" />
        </div>

        <section className="grid gap-3 md:grid-cols-3">
          {d.page.acts.map((a, i) => (
            <div key={a.t} className="rounded-2xl border border-border bg-card/80 p-5 animate-fade-up" style={{ animationDelay: `${i * 60}ms` }}>
              <p className="font-display font-semibold text-brand">{a.t}</p>
              <p className="mt-1 text-sm text-muted">{a.d}</p>
            </div>
          ))}
        </section>

        {status.isPending ? <div className="grid gap-4 md:grid-cols-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-72" />)}</div>
          : !st?.enabled ? (
            <Card className="border-dashed" data-testid="demo-disabled">
              <CardContent className="space-y-3 py-8 text-center">
                <p className="font-display text-lg font-semibold">{d.page.disabledTitle}</p>
                <p className="mx-auto max-w-xl text-sm text-muted">{d.page.disabledBody}</p>
                <Button asChild><Link href="/login">{d.page.login}</Link></Button>
              </CardContent>
            </Card>
          ) : (
            <>
              <section aria-labelledby="choose" className="space-y-4">
                <h2 id="choose" className="font-display text-xl font-semibold">{d.page.choose}</h2>
                <div className="grid gap-4 md:grid-cols-3">
                  {st.profiles.map((p, i) => {
                    const story = d.profiles[p.account];
                    return (
                      <article key={p.account} data-testid={`demo-profile-${p.account}`}
                        className={cn("group flex flex-col rounded-2xl border bg-card p-5 shadow-sm transition hover:-translate-y-0.5 hover:shadow-md animate-fade-up",
                          i === 0 ? "border-primary/40 ring-1 ring-primary/20" : "border-border")} style={{ animationDelay: `${120 + i * 70}ms` }}>
                        <div className="flex items-start justify-between gap-2">
                          <BusinessLogo businessId={p.account} name={p.business} src={DEMO_LOGO[p.account]}
                            className="size-24 rounded-3xl text-2xl shadow-sm transition group-hover:scale-[1.03]" />
                          <div className="flex flex-col items-end gap-1">
                            {i === 0 && <Badge variant="brand">{d.page.recommended}</Badge>}
                            <Badge variant="gold">{m.common.demoData}</Badge>
                          </div>
                        </div>
                        <p className="mt-4 text-xs font-medium text-primary">{story.kind}</p>
                        <h3 className="font-display text-lg font-bold">{p.business}</h3>
                        <p className="flex items-center gap-1 text-sm text-muted"><MapPinned className="size-3.5" />{m.wilayats[p.wilayat as keyof typeof m.wilayats] ?? p.wilayat}</p>
                        <p className="mt-1 text-xs text-muted">{p.products}</p>
                        <ul className="mt-4 flex-1 space-y-1.5 text-sm">
                          {story.story.map((s) => <li key={s} className="flex gap-2"><span className="mt-2 size-1.5 shrink-0 rounded-full bg-primary" />{s}</li>)}
                        </ul>
                        <Button className="mt-5 w-full" onClick={() => enter(p.account)} loading={busy === p.account} disabled={!!busy}
                          data-testid={`demo-start-${p.account}`}>
                          <Play className="rtl:-scale-x-100" />{busy === p.account ? d.page.starting : d.page.start}
                        </Button>
                      </article>
                    );
                  })}
                </div>
              </section>

              <section aria-labelledby="roles" className="space-y-3">
                <h2 id="roles" className="font-display text-lg font-semibold">{d.page.roles}</h2>
                <div className="grid gap-3 md:grid-cols-3">
                  <RoleCard icon={Landmark} title={d.page.financier} onOpen={() => enter("financier")} busy={busy === "financier"} disabled={!!busy} testId="demo-role-financier" label={d.page.open} />
                  <RoleCard icon={Building2} title={d.page.analyst} onOpen={() => enter("analyst")} busy={busy === "analyst"} disabled={!!busy} testId="demo-role-analyst" label={d.page.open} />
                  <div className="rounded-2xl border border-dashed border-border bg-card/60 p-4">
                    <p className="flex items-center gap-2 font-semibold"><ShieldCheck className="size-4 text-primary" />{d.page.admin}</p>
                    <p className="mt-1 text-xs text-muted">{d.page.adminNote}</p>
                  </div>
                </div>
              </section>
            </>
          )}

        <section className="space-y-2 rounded-2xl border border-border bg-card/70 p-5 text-sm text-muted">
          <p className="flex items-start gap-2"><WifiOff className="mt-0.5 size-4 shrink-0 text-primary" />{d.page.offline}</p>
          <p className="flex items-start gap-2" data-testid="demo-synthetic-note"><Sparkles className="mt-0.5 size-4 shrink-0 text-accent" />{d.page.synthetic}</p>
        </section>
      </main>
    </div>
  );
}

function RoleCard({ icon: Icon, title, onOpen, busy, disabled, testId, label }: {
  icon: typeof Landmark; title: string; onOpen: () => void; busy: boolean; disabled: boolean; testId: string; label: string;
}) {
  return (
    <div className="flex items-center gap-3 rounded-2xl border border-border bg-card p-4">
      <span className="grid size-10 place-items-center rounded-xl bg-muted-bg text-brand"><Icon className="size-5" /></span>
      <p className="font-semibold">{title}</p>
      <Button size="sm" variant="secondary" className="ms-auto" onClick={onOpen} loading={busy} disabled={disabled} data-testid={testId}>{label}</Button>
    </div>
  );
}
