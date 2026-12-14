"use client";
// Recommendations feed (GET /intel/recommendations). Each item shows the six parts the server stored: what was
// detected, the supporting evidence, why it matters, the next action, the estimated impact and the confidence.
// Nothing here acts on the business: buttons only change the recommendation's own status or record feedback.
import * as React from "react";
import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  AlertOctagon, AlertTriangle, ArrowUpRight, CheckCircle2, EyeOff, FileBarChart2, Info, Lightbulb, RefreshCw, RotateCcw,
  Sparkles, ThumbsDown, ThumbsUp, Zap,
} from "lucide-react";
import { Alert } from "@/components/ui/alert";
import { GateNotice, isGate } from "@/components/p5/upgrade";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/misc";
import { Money } from "@/components/ui/money";
import { Select, useErrorText } from "@/components/finance/ui";
import { api } from "@/lib/api";
import { useBiz } from "@/lib/finance";
import { bidiText, FEEDBACK_REASONS, safeLink, useRecs, type Rec } from "@/lib/intel";
import { cn } from "@/lib/utils";
import { useIntelT } from "@/messages/intel";

const TABS = ["active", "done", "dismissed", "resolved", "all"] as const;
const SEV_STYLE: Record<Rec["severity"], string> = {
  critical: "border-danger/50 bg-danger-bg/40", serious: "border-warning/60 bg-warning-bg/40",
  warning: "border-warning/40", info: "border-border",
};
const SEV_BADGE = { critical: "danger", serious: "warning", warning: "warning", info: "neutral" } as const;
const KIND_ICON = { risk: AlertTriangle, anomaly: Zap, opportunity: Lightbulb, summary: Sparkles, report: FileBarChart2, info: Info };
// Evidence keys that are identifiers or nested structures, not facts to show in the list.
const HIDDEN_EV = new Set(["category_key", "category_ar", "category_en", "product_id", "transaction_id", "history", "components", "top", "reasons", "status", "direction"]);

export function RecsSection({ highlight }: { highlight: string | null }) {
  const { t, fmt, locale } = useIntelT();
  const { base } = useBiz();
  const qc = useQueryClient();
  const errText = useErrorText();
  const [tab, setTab] = React.useState<(typeof TABS)[number]>("active");
  const [running, setRunning] = React.useState(false);
  const q = useRecs(highlight ? "all" : tab);
  const data = q.data;
  const df = new Intl.DateTimeFormat(locale === "ar" ? "ar-OM" : "en-GB", { dateStyle: "medium", timeStyle: "short", numberingSystem: "latn" });

  async function runNow() {
    setRunning(true);
    try {
      const s = await api<{ created: number; updated: number; resolved: number }>(`${base}/intel/monitor/run`, { method: "POST", body: {} });
      toast.success(fmt(t.rec.ran, { n: s.created + s.updated }));
      await qc.invalidateQueries({ queryKey: ["intel"] });
    } catch (e) {
      toast.error(errText(e));
    } finally {
      setRunning(false);
    }
  }

  const items = highlight && data ? [...data.items].sort((a, b) => Number(b.id === highlight) - Number(a.id === highlight)) : data?.items;
  return (
    <Card data-testid="recs-section">
      <CardHeader className="gap-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <CardTitle className="flex items-center gap-2"><Lightbulb className="size-5 text-primary" />{t.rec.title}</CardTitle>
            <CardDescription>{t.rec.subtitle}</CardDescription>
          </div>
          <div className="flex flex-col items-end gap-1">
            <Button size="sm" variant="secondary" onClick={runNow} loading={running} data-testid="run-monitor"><RefreshCw />{running ? t.rec.running : t.rec.run}</Button>
            <span className="text-xs text-muted" data-testid="last-run">{data?.last_run_at ? fmt(t.common.updated, { t: df.format(new Date(data.last_run_at)) }) : t.common.never}</span>
          </div>
        </div>
        <div className="flex flex-wrap gap-1.5" role="tablist">
          {TABS.map((k) => {
            const n = k === "active" ? (data?.counts.new ?? 0) + (data?.counts.seen ?? 0) : k === "all" ? undefined : data?.counts[k];
            return (
              <button key={k} type="button" role="tab" aria-selected={!highlight && tab === k} onClick={() => { setTab(k); if (highlight) history.replaceState(null, "", "/app/insights"); }}
                data-testid={`rec-tab-${k}`}
                className={cn("rounded-full px-3 py-1 text-xs transition-colors", !highlight && tab === k ? "bg-primary text-primary-fg" : "bg-muted-bg text-muted hover:text-foreground")}>
                {t.rec.tabs[k]}{n ? <span className="ms-1 tabular">({n})</span> : null}
              </button>
            );
          })}
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        <p className="flex items-start gap-2 rounded-xl bg-mint/50 px-3 py-2 text-xs" data-testid="safety-note"><CheckCircle2 className="mt-0.5 size-3.5 shrink-0 text-primary" />{t.rec.safety}</p>
        {q.isError && (isGate(q.error) ? <GateNotice error={q.error} /> : <Alert variant="danger">{errText(q.error)}</Alert>)}
        {!items ? (q.isError ? null : <Skeleton className="h-40" />) : items.length === 0 ? (
          <p className="py-8 text-center text-sm text-muted" data-testid="recs-empty">{tab === "active" ? t.rec.emptyActive : t.rec.empty}</p>
        ) : (
          <ul className="space-y-3" data-testid="recs-list">
            {items.map((r) => <RecCard key={r.id} r={r} highlighted={r.id === highlight} />)}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

function evValue(k: string, v: unknown, methods: Record<string, string>) {
  if (typeof v === "number" && k.endsWith("_baisa")) return <Money baisa={v} />;
  if (k.endsWith("_pct")) return <bdi dir="ltr" className="tabular">{String(v)}%</bdi>;
  if (k.startsWith("method_") && typeof v === "string") return methods[v] ?? v;
  return <bdi className="tabular">{String(v)}</bdi>;
}

function RecCard({ r, highlighted }: { r: Rec; highlighted: boolean }) {
  const { t, locale } = useIntelT();
  const { base } = useBiz();
  const qc = useQueryClient();
  const errText = useErrorText();
  const ref = React.useRef<HTMLLIElement>(null);
  const [busy, setBusy] = React.useState<string | null>(null);
  const [fbOpen, setFbOpen] = React.useState(false);
  const [reason, setReason] = React.useState<string>("not_relevant");
  const [note, setNote] = React.useState("");
  const txt = r.text[locale] ?? r.text.ar;
  const Icon = r.severity === "critical" ? AlertOctagon : KIND_ICON[r.kind] ?? Info;

  React.useEffect(() => {
    if (!highlighted) return;
    ref.current?.scrollIntoView({ behavior: "smooth", block: "center" });
    if (r.status === "new") void api(`${base}/intel/recommendations/${r.id}/status`, { method: "POST", body: { status: "seen" } })
      .then(() => qc.invalidateQueries({ queryKey: ["intel", "notifications"] })).catch(() => undefined);
  }, [highlighted]); // eslint-disable-line react-hooks/exhaustive-deps

  async function post(path: string, body: unknown, key: string) {
    setBusy(key);
    try {
      await api(`${base}/intel/recommendations/${r.id}/${path}`, { method: "POST", body });
      await qc.invalidateQueries({ queryKey: ["intel"] });
      if (path === "feedback") { toast.success(t.rec.thanks); setFbOpen(false); }
    } catch (e) {
      toast.error(errText(e));
    } finally {
      setBusy(null);
    }
  }

  const ev = Object.entries(r.evidence).filter(([k, v]) => !HIDDEN_EV.has(k) && v !== null && typeof v !== "object");
  const category = locale === "ar" ? r.evidence.category_ar : r.evidence.category_en;
  return (
    <li ref={ref} id={`rec-${r.id}`} data-testid={`rec-${r.code}`} data-rec-id={r.id}
      className={cn("rounded-2xl border p-4", SEV_STYLE[r.severity], highlighted && "ring-2 ring-primary", (r.status === "dismissed" || r.status === "resolved") && "opacity-75")}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <p className="flex items-center gap-2 font-display font-semibold text-brand"><Icon className="size-4 shrink-0" />{bidiText(txt.title)}</p>
        <div className="flex flex-wrap gap-1">
          <Badge variant={SEV_BADGE[r.severity]}>{t.rec.sev[r.severity]}</Badge>
          <Badge variant="outline">{t.rec.kind[r.kind]}</Badge>
          {r.status !== "new" && <Badge variant="neutral" data-testid="rec-status">{t.rec.status[r.status]}</Badge>}
        </div>
      </div>
      <div className="mt-3 grid gap-3 text-sm md:grid-cols-2">
        <Part label={t.rec.detected}><span data-testid="rec-detected">{bidiText(txt.detected)}</span></Part>
        <Part label={t.rec.why}>{bidiText(txt.why)}</Part>
        <Part label={t.rec.evidence} className="md:col-span-2">
          <div className="flex flex-wrap gap-1.5" data-testid="rec-evidence">
            {typeof category === "string" && <EvChip k={t.rec.ev.category} v={category} />}
            {ev.map(([k, v]) => <EvChip key={k} k={t.rec.ev[k] ?? k} v={evValue(k, v, t.fc.methods)} />)}
          </div>
        </Part>
        <Part label={t.rec.action}>
          <span>{bidiText(txt.action)}</span>
          {r.action?.link && (
            <Button asChild size="sm" variant="soft" className="ms-2 mt-1 h-7 px-2.5 text-xs">
              <Link href={safeLink(r.action.link)}><ArrowUpRight />{t.rec.open}</Link>
            </Button>
          )}
        </Part>
        <div className="grid grid-cols-2 gap-3">
          <Part label={t.rec.impact}>
            {r.impact ? <span data-testid="rec-impact"><Money baisa={r.impact.amount_baisa} className="font-semibold" /> <span className="text-xs text-muted">{t.rec.basis[r.impact.basis] ?? r.impact.basis}</span></span> : <span className="text-muted">—</span>}
          </Part>
          <Part label={t.rec.confidence}>
            <span data-testid="rec-confidence">{t.rec.conf[r.confidence]}</span>
            <span className="block text-xs text-muted">{t.rec.confReason[r.confidence_reason] ?? r.confidence_reason}</span>
          </Part>
        </div>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-border/60 pt-3">
        {(r.status === "new" || r.status === "seen") && <>
          <Button size="sm" variant="secondary" onClick={() => post("status", { status: "done" }, "done")} loading={busy === "done"} disabled={!!busy} data-testid="rec-done"><CheckCircle2 />{t.rec.markDone}</Button>
          <Button size="sm" variant="ghost" onClick={() => post("status", { status: "dismissed" }, "dismiss")} loading={busy === "dismiss"} disabled={!!busy} data-testid="rec-dismiss"><EyeOff />{t.rec.dismiss}</Button>
        </>}
        {(r.status === "done" || r.status === "dismissed") && (
          <Button size="sm" variant="ghost" onClick={() => post("status", { status: "new" }, "restore")} loading={busy === "restore"} disabled={!!busy} data-testid="rec-restore"><RotateCcw />{t.rec.restore}</Button>
        )}
        <span className="ms-auto flex items-center gap-1 text-xs text-muted">
          {r.feedback ? <span data-testid="rec-feedback-saved">{t.rec.thanks}</span> : <>
            {t.rec.helpful}
            <Button size="icon" variant="ghost" className="size-8" aria-label={t.rec.yes} onClick={() => post("feedback", { useful: true }, "fb")} disabled={!!busy} data-testid="rec-useful"><ThumbsUp className="size-4" /></Button>
            <Button size="icon" variant="ghost" className="size-8" aria-label={t.rec.no} onClick={() => setFbOpen(!fbOpen)} disabled={!!busy} data-testid="rec-not-useful"><ThumbsDown className="size-4" /></Button>
          </>}
        </span>
      </div>
      {fbOpen && (
        <div className="mt-2 flex flex-wrap items-end gap-2 rounded-xl bg-muted-bg/50 p-3" data-testid="rec-feedback-form">
          <label className="text-xs">
            <span className="mb-1 block text-muted">{t.rec.reasonQ}</span>
            <Select value={reason} onChange={(e) => setReason(e.target.value)} className="h-9 text-sm" data-testid="rec-reason">
              {FEEDBACK_REASONS.map((k) => <option key={k} value={k}>{t.rec.reasons[k]}</option>)}
            </Select>
          </label>
          <label className="min-w-40 flex-1 text-xs">
            <span className="mb-1 block text-muted">{t.rec.note}</span>
            <Input value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} className="h-9" />
          </label>
          <Button size="sm" onClick={() => post("feedback", { useful: false, reason, note: note.trim() || null }, "fb")} loading={busy === "fb"} data-testid="rec-feedback-send">{t.rec.send}</Button>
        </div>
      )}
    </li>
  );
}

function Part({ label, children, className }: { label: string; children: React.ReactNode; className?: string }) {
  return (
    <dl className={className}>
      <dt className="mb-0.5 text-xs font-semibold text-muted">{label}</dt>
      <dd>{children}</dd>
    </dl>
  );
}

function EvChip({ k, v }: { k: string; v: React.ReactNode }) {
  return <span className="inline-flex items-center gap-1 rounded-lg bg-card px-2 py-1 text-xs ring-1 ring-border"><span className="text-muted">{k}:</span><span className="font-medium">{v}</span></span>;
}
