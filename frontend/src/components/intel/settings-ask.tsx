"use client";
import * as React from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Bell, MessageCircleQuestion, Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Chip, Skeleton } from "@/components/ui/misc";
import { Select, useErrorText } from "@/components/finance/ui";
import { ResultCard } from "@/components/ai/cards";
import { streamChat, type Message } from "@/lib/ai";
import { api } from "@/lib/api";
import { baisaToOmr, omrToBaisa, useBiz } from "@/lib/finance";
import type { MonitorSettings } from "@/lib/intel";
import { useIntelT } from "@/messages/intel";

// ------------------------------------------------------------------------------------------------ alert settings
export function AlertSettings() {
  const { t } = useIntelT();
  const { base } = useBiz();
  const q = useQuery({ queryKey: ["intel", "settings", base], enabled: !!base, queryFn: () => api<MonitorSettings>(`${base}/intel/settings`) });
  return (
    <Card data-testid="alert-settings">
      <CardHeader><CardTitle className="flex items-center gap-2 text-base"><Bell className="size-4 text-primary" />{t.settings.title}</CardTitle></CardHeader>
      <CardContent>{!q.data ? <Skeleton className="h-48" /> : <SettingsForm s={q.data} />}</CardContent>
    </Card>
  );
}

function SettingsForm({ s }: { s: MonitorSettings }) {
  const { t } = useIntelT();
  const { base } = useBiz();
  const qc = useQueryClient();
  const errText = useErrorText();
  const [v, setV] = React.useState({ low: baisaToOmr(s.low_cash_baisa), pct: String(s.expense_increase_pct), days: String(s.receivable_days),
    weekly: s.weekly_summary, monthly: s.monthly_report, sev: s.notify_min_severity as string });
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<string | null>(null);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    const low = omrToBaisa(v.low);
    if (low === null) { setErr(t.settings.lowCash); return; }
    setBusy(true);
    setErr(null);
    try {
      await api(`${base}/intel/settings`, { method: "PUT", body: {
        low_cash_baisa: low, expense_increase_pct: Number(v.pct), receivable_days: Number(v.days),
        weekly_summary: v.weekly, monthly_report: v.monthly, notify_min_severity: v.sev,
      } });
      toast.success(t.settings.saved);
      await qc.invalidateQueries({ queryKey: ["intel"] });
    } catch (e) {
      setErr(errText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={save} className="space-y-3">
            <Field id="st-low" label={t.settings.lowCash} hint={t.settings.lowCashHint}>
              <Input id="st-low" inputMode="decimal" dir="ltr" value={v.low} onChange={(e) => setV({ ...v, low: e.target.value })} data-testid="st-low" />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field id="st-pct" label={t.settings.expensePct}>
                <Input id="st-pct" type="number" min={5} max={500} dir="ltr" value={v.pct} onChange={(e) => setV({ ...v, pct: e.target.value })} />
              </Field>
              <Field id="st-days" label={t.settings.receivableDays}>
                <Input id="st-days" type="number" min={7} max={365} dir="ltr" value={v.days} onChange={(e) => setV({ ...v, days: e.target.value })} />
              </Field>
            </div>
            <Field id="st-sev" label={t.settings.minSev}>
              <Select id="st-sev" value={v.sev} onChange={(e) => setV({ ...v, sev: e.target.value })}>
                {(["info", "warning", "serious", "critical"] as const).map((s) => <option key={s} value={s}>{t.rec.sev[s]}</option>)}
              </Select>
            </Field>
            <div className="flex flex-wrap gap-4 text-sm">
              <label className="flex items-center gap-2"><input type="checkbox" className="size-4 accent-[var(--primary)]" checked={v.weekly} onChange={(e) => setV({ ...v, weekly: e.target.checked })} />{t.settings.weekly}</label>
              <label className="flex items-center gap-2"><input type="checkbox" className="size-4 accent-[var(--primary)]" checked={v.monthly} onChange={(e) => setV({ ...v, monthly: e.target.checked })} />{t.settings.monthly}</label>
            </div>
            {err && <p role="alert" className="text-sm text-danger">{err}</p>}
            <Button type="submit" size="sm" loading={busy} data-testid="st-save">{t.settings.save}</Button>
          </form>
  );
}

// ------------------------------------------------------------------------------------------------ ask
export function AskInsights() {
  const { t, locale } = useIntelT();
  const { base } = useBiz();
  const errText = useErrorText();
  const [conv, setConv] = React.useState<string | null>(null);
  const [text, setText] = React.useState("");
  const [busy, setBusy] = React.useState<string | null>(null);
  const [answer, setAnswer] = React.useState<{ q: string; m: Message } | null>(null);

  async function ask(question: string) {
    if (!base || !question.trim()) return;
    setBusy(question);
    try {
      const r = await streamChat(base, { message: question.trim(), conversation_id: conv, channel: "text", lang: locale }, () => undefined);
      setConv(r.conversation_id);
      setAnswer({ q: question.trim(), m: r.message });
      setText("");
    } catch (e) {
      toast.error(errText(e));
    } finally {
      setBusy(null);
    }
  }

  return (
    <Card data-testid="ask-insights">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base"><MessageCircleQuestion className="size-4 text-primary" />{t.ask.title}</CardTitle>
        <CardDescription>{t.ask.subtitle}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="flex flex-wrap gap-2">
          {t.ask.questions.map((qq, i) => (
            <Chip key={qq} onClick={() => ask(qq)} disabled={!!busy} className="min-h-9 px-3 text-xs" data-testid={`ask-q-${i}`}>{qq}</Chip>
          ))}
        </div>
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); void ask(text); }}>
          <Input value={text} maxLength={500} onChange={(e) => setText(e.target.value)} placeholder={t.ask.placeholder} data-testid="ask-input" />
          <Button type="submit" loading={!!busy && busy === text} disabled={!!busy || !text.trim()}><Send />{t.ask.ask}</Button>
        </form>
        {busy && <Skeleton className="h-28" />}
        {answer && !busy && (
          <div data-testid="ask-answer" className="rounded-2xl bg-muted-bg/40 p-3">
            <p className="text-xs font-semibold text-muted">{answer.q}</p>
            <p className="mt-1 whitespace-pre-line text-sm leading-relaxed" data-testid="ask-answer-text">{answer.m.content}</p>
            {answer.m.cards.map((c, i) => <ResultCard key={i} card={c} />)}
            {conv && <Button asChild size="sm" variant="ghost" className="mt-2"><Link href={`/app/assistant?c=${conv}`}>{t.ask.openChat}</Link></Button>}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
