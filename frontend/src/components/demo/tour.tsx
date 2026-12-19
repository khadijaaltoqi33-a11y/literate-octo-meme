"use client";
import * as React from "react";
import { usePathname, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { Check, ChevronLeft, ChevronRight, Cpu, ListChecks, Loader2, Maximize2, Minimize2, Play, RotateCcw, Send, Sparkles, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { useAuth } from "@/components/auth/auth-provider";
import { DemoResetDialog } from "@/components/demo/reset-dialog";
import { api, ApiError } from "@/lib/api";
import type { AiStatus } from "@/lib/ai";
import { ASK_PHRASE, demoSignIn, PHRASES, setTour, STEPS, useTour, type DemoAccount, type DemoEventKind, type Tour } from "@/lib/demo";
import { cn } from "@/lib/utils";
import { useDemoText } from "@/messages/demo";

/** Full page load after switching the signed-in account, so no query of the previous session is reused. */
function hardNavigate(path: string) {
  window.location.assign(path);
}

const HIDDEN = ["/", "/demo", "/login", "/register", "/onboarding", "/verify"];

/** Send a sentence to the assistant: directly if it is open, otherwise open it with ?q= (it sends once). */
export function sendToAssistant(router: ReturnType<typeof useRouter>, pathname: string, text: string) {
  if (pathname === "/app/assistant") window.dispatchEvent(new CustomEvent("dafter:assistant-send", { detail: text }));
  else router.push(`/app/assistant?q=${encodeURIComponent(text)}`);
}

export function DemoTour() {
  const tour = useTour();
  const { user, status } = useAuth();
  const pathname = usePathname();
  if (!tour?.active || status !== "authenticated" || !user?.is_demo) return null;
  if (HIDDEN.includes(pathname) || pathname.startsWith("/share/")) return null;
  return <Panel tour={tour} />;
}

function Panel({ tour }: { tour: Tour }) {
  const { d, fmt, locale } = useDemoText();
  const { user } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const [switching, setSwitching] = React.useState(false);
  const [listOpen, setListOpen] = React.useState(false);
  const [resetOpen, setResetOpen] = React.useState(false);
  const total = STEPS.length;
  const finished = tour.step >= total;
  const step = STEPS[Math.min(tour.step, total - 1)];
  const text = d.steps[step.key];
  const phrase = PHRASES[tour.profile];
  const isOwner = user?.role === "owner";
  const ai = useQuery({ queryKey: ["ai-status"], queryFn: () => api<AiStatus>("/ai/status"), staleTime: 60_000, enabled: isOwner });

  // Advance only on real events reported by the pages (preview produced, transaction saved, answer received…).
  React.useEffect(() => {
    const on = (e: Event) => {
      const kind = (e as CustomEvent<DemoEventKind>).detail;
      setTour((t) => {
        if (!t || t.step >= STEPS.length) return t;
        const j = [t.step, t.step + 1].find((i) => STEPS[i]?.advanceOn === kind);
        if (j === undefined) return t;
        const done = Array.from(new Set([...t.done, ...STEPS.slice(0, j + 1).map((s) => s.key)]));
        // the passport step stays in place so the judge can look at the result
        return { ...t, done, step: kind === "passport" ? j : j + 1 };
      });
    };
    window.addEventListener("dafter:demo", on);
    return () => window.removeEventListener("dafter:demo", on);
  }, []);

  /** Make sure the right fictional account is signed in. Returns "same", "switched" or null (failed). */
  async function ensureAccount(as: "owner" | "analyst"): Promise<"same" | "switched" | null> {
    const want: DemoAccount = as === "analyst" ? "analyst" : tour.profile;
    const ok = as === "analyst" ? user?.role === "econ_analyst" : user?.role === "owner" && user.email?.startsWith(`${tour.profile}@`);
    if (ok) return "same";
    setSwitching(true);
    try {
      await demoSignIn(want);
      return "switched";
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message_for(locale) : String(e));
      setSwitching(false);
      return null;
    }
  }

  async function goTo(i: number, run = false) {
    if (i >= total) {
      const cur = STEPS[tour.step];
      setTour({ ...tour, step: total, done: cur && !cur.advanceOn ? Array.from(new Set([...tour.done, cur.key])) : tour.done });
      return;
    }
    const s = STEPS[i];
    const acct = await ensureAccount(s.as);
    if (!acct) return;
    // moving on marks a plain step as seen; a step that waits for a real event is only marked by that event
    const cur = STEPS[tour.step];
    const done = i > tour.step && cur && !cur.advanceOn ? Array.from(new Set([...tour.done, cur.key])) : tour.done;
    setTour({ ...tour, step: i, collapsed: false, done });
    // a different account: load the target page fresh so nothing from the previous session is reused
    if (acct === "switched") { hardNavigate(s.route); return; }
    if (run && s.key === "record") sendToAssistant(router, pathname, phrase.record);
    else if (run && s.key === "ask") sendToAssistant(router, pathname, ASK_PHRASE);
    else if (pathname !== s.route || run) router.push(s.route);
  }

  async function backToOwner() {
    const acct = await ensureAccount("owner");
    if (acct === "switched") hardNavigate("/app");
    else if (acct) router.push("/app");
  }
  async function openFinancier() {
    setSwitching(true);
    try { await demoSignIn("financier"); hardNavigate("/financier"); }
    catch (e) { toast.error(e instanceof ApiError ? e.message_for(locale) : String(e)); setSwitching(false); }
  }

  if (tour.collapsed) {
    return (
      <button onClick={() => setTour({ ...tour, collapsed: false })} data-testid="tour-expand" aria-label={d.tour.expand}
        className="fixed bottom-[calc(5.25rem+env(safe-area-inset-bottom))] end-3 z-40 flex items-center gap-2 rounded-full bg-brand px-3 py-2 dark:bg-[#124c40] lg:px-4 lg:py-2.5 text-sm font-semibold text-white shadow-xl transition hover:brightness-110 lg:bottom-5 lg:end-5">
        <Sparkles className="size-4 text-accent" /><span className="hidden lg:inline">{d.tour.title}</span>
        <span className="rounded-full bg-white/15 px-2 py-0.5 text-xs tabular-nums">{Math.min(tour.step + 1, total)}/{total}</span>
        <Maximize2 className="size-3.5 opacity-70" />
      </button>
    );
  }

  const engine = ai.data ? (ai.data.mode === "llm" ? fmt(d.tour.llm, { p: ai.data.active_provider ?? "" }) : d.tour.rules) : null;
  const waitingFor = !finished && step.advanceOn && !tour.done.includes(step.key) ? d.tour.waiting[step.advanceOn] : null;

  return (
    <>
      <aside role="complementary" aria-label={d.tour.title} data-testid="demo-tour" data-step={finished ? "done" : step.key}
        className="fixed inset-x-2 bottom-[calc(4.75rem+env(safe-area-inset-bottom))] z-40 max-h-[60dvh] overflow-y-auto rounded-2xl border border-brand/20 bg-card/98 shadow-2xl ring-1 ring-black/5 backdrop-blur animate-fade-up lg:inset-x-auto lg:bottom-5 lg:end-5 lg:w-[23rem]">
        <header className="flex items-center gap-2 rounded-t-2xl bg-brand px-4 py-2.5 text-white dark:bg-[#124c40]">
          <Sparkles className="size-4 text-accent" />
          <p className="font-display text-sm font-semibold">{d.tour.title}</p>
          <span className="ms-auto text-xs tabular-nums opacity-80" data-testid="tour-counter">
            {finished ? "✓" : fmt(d.tour.stepOf, { n: tour.step + 1, total })}
          </span>
          <button className="grid size-7 place-items-center rounded-md hover:bg-white/10" onClick={() => setTour({ ...tour, collapsed: true })} aria-label={d.tour.minimize} data-testid="tour-minimize">
            <Minimize2 className="size-3.5" />
          </button>
          <button className="grid size-7 place-items-center rounded-md hover:bg-white/10" onClick={() => setTour(null)} aria-label={d.tour.end} data-testid="tour-end">
            <X className="size-4" />
          </button>
        </header>

        {/* step indicator — every segment is a shortcut */}
        <ol className="flex gap-1 px-4 pt-3" aria-label={d.tour.all}>
          {STEPS.map((s, i) => (
            <li key={s.key} className="flex-1">
              <button onClick={() => goTo(i)} aria-label={`${i + 1}. ${d.steps[s.key].title}`} aria-current={i === tour.step ? "step" : undefined}
                data-testid={`tour-dot-${s.key}`} disabled={switching}
                className={cn("block h-1.5 w-full rounded-full transition-colors",
                  i === tour.step ? "bg-primary" : tour.done.includes(s.key) ? "bg-primary/45" : "bg-border hover:bg-muted")} />
            </li>
          ))}
        </ol>

        <div className="space-y-3 px-4 pb-4 pt-3" aria-live="polite">
          {finished ? (
            <>
              <p className="font-display text-base font-semibold text-brand" data-testid="tour-done">{d.tour.doneTitle}</p>
              <p className="text-sm text-muted">{d.tour.doneBody}</p>
              <div className="flex flex-wrap gap-2">
                <Button size="sm" onClick={openFinancier} loading={switching} data-testid="tour-financier">{d.tour.openFinancier}</Button>
                <Button size="sm" variant="secondary" onClick={backToOwner} disabled={switching}>{d.tour.backOwner}</Button>
                <Button size="sm" variant="ghost" onClick={() => goTo(0)} disabled={switching}><Play />{d.tour.restart}</Button>
              </div>
            </>
          ) : (
            <>
              <div key={step.key} className="animate-fade-up space-y-1.5">
                <p className="font-display text-base font-semibold text-brand" data-testid="tour-title">{text.title}</p>
                <p className="text-sm leading-6 text-muted">{fmt(text.body, { p: phrase.product })}</p>
              </div>

              {(step.key === "record" || step.key === "ask") && (
                <div className="rounded-xl border border-dashed border-primary/40 bg-mint/50 p-3">
                  <p className="text-[11px] font-medium text-brand">{d.tour.say}</p>
                  <p className="mt-1 font-semibold" dir="rtl" data-testid="tour-phrase">«{step.key === "record" ? phrase.record : ASK_PHRASE}»</p>
                  {step.key === "record" && <p className="mt-1 text-[11px] text-muted">{d.tour.orMic}</p>}
                </div>
              )}
              {step.key === "economy" && user?.role !== "econ_analyst" && <p className="text-xs text-muted">{d.tour.switchAs}</p>}
              {waitingFor && (
                <p className="flex items-center gap-1.5 text-xs text-muted" data-testid="tour-waiting">
                  <Loader2 className="size-3 animate-spin" />{fmt(d.tour.waitingFor, { e: waitingFor })}
                </p>
              )}

              <div className="flex flex-wrap items-center gap-2">
                {text.action && (step.key === "record" || step.key === "ask" || step.key === "updated" || pathname !== step.route) && (
                  <Button size="sm" onClick={() => goTo(tour.step, true)} loading={switching} data-testid="tour-action">
                    {step.key === "record" || step.key === "ask" ? <Send className="rtl:-scale-x-100" /> : <Play className="rtl:-scale-x-100" />}{text.action}
                  </Button>
                )}
                <div className="ms-auto flex gap-1">
                  <Button size="sm" variant="ghost" onClick={() => goTo(tour.step - 1)} disabled={tour.step === 0 || switching} aria-label={d.tour.prev} data-testid="tour-prev">
                    <ChevronRight className="ltr:rotate-180" />{d.tour.prev}
                  </Button>
                  <Button size="sm" variant="secondary" onClick={() => goTo(tour.step + 1)} disabled={switching} data-testid="tour-next">
                    {tour.step === total - 1 ? d.tour.finish : d.tour.next}<ChevronLeft className="ltr:rotate-180" />
                  </Button>
                </div>
              </div>
            </>
          )}

          <footer className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-border pt-2 text-xs">
            <button className="flex items-center gap-1 text-primary hover:underline" onClick={() => setListOpen(true)} data-testid="tour-all"><ListChecks className="size-3.5" />{d.tour.all}</button>
            <button className="flex items-center gap-1 text-danger hover:underline" onClick={() => setResetOpen(true)} data-testid="tour-reset"><RotateCcw className="size-3.5" />{d.tour.reset}</button>
            {user?.role === "econ_analyst" && !finished && <button className="text-primary hover:underline" onClick={backToOwner}>{d.tour.backOwner}</button>}
            {engine && <Badge variant="gold" className="w-full justify-center whitespace-normal text-center" data-testid="tour-engine"><Cpu />{engine}</Badge>}
            {switching && <span className="flex items-center gap-1 text-muted"><Loader2 className="size-3 animate-spin" />{d.tour.switching}</span>}
          </footer>
        </div>
      </aside>

      <Dialog open={listOpen} onOpenChange={setListOpen}>
        <DialogContent closeLabel={d.reset.cancel}>
          <DialogHeader><DialogTitle>{d.tour.all}</DialogTitle></DialogHeader>
          <ol className="space-y-1" data-testid="tour-list">
            {STEPS.map((s, i) => (
              <li key={s.key}>
                <button onClick={() => { setListOpen(false); void goTo(i); }}
                  className={cn("flex w-full items-center gap-3 rounded-xl px-3 py-2 text-start text-sm hover:bg-muted-bg", i === tour.step && "bg-mint text-brand")}>
                  <span className={cn("grid size-6 shrink-0 place-items-center rounded-full text-xs tabular-nums",
                    tour.done.includes(s.key) ? "bg-primary text-primary-fg" : "bg-muted-bg text-muted")}>
                    {tour.done.includes(s.key) ? <Check className="size-3.5" /> : i + 1}
                  </span>
                  <span className="font-medium">{d.steps[s.key].title}</span>
                </button>
              </li>
            ))}
          </ol>
        </DialogContent>
      </Dialog>
      <DemoResetDialog open={resetOpen} onOpenChange={setResetOpen} />
    </>
  );
}
