"use client";
// Business health indicator (GET /intel/health). Score, components and history are computed by the server.
import * as React from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { HeartPulse, ShieldCheck, TrendingDown, TrendingUp, Wrench } from "lucide-react";
import { Alert } from "@/components/ui/alert";
import { GateNotice, isGate } from "@/components/p5/upgrade";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/misc";
import { Money } from "@/components/ui/money";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useErrorText } from "@/components/finance/ui";
import { monthLabel, ViewToggle } from "@/components/finance/charts";
import { useHealth, type Health, type HealthComponent } from "@/lib/intel";
import { cn } from "@/lib/utils";
import { useIntelT } from "@/messages/intel";

const bandTone = (s: number | null) => (s === null ? "text-muted" : s >= 75 ? "text-success" : s >= 50 ? "text-warning" : "text-danger");
const barTone = (s: number | null) => (s === null ? "bg-muted" : s >= 75 ? "bg-success" : s >= 50 ? "bg-warning" : "bg-danger");

export function HealthSection() {
  const { t, fmt, locale } = useIntelT();
  const errText = useErrorText();
  const q = useHealth();
  const h = q.data;
  return (
    <Card data-testid="health-section">
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><HeartPulse className="size-5 text-primary" />{t.hl.title}</CardTitle>
        <CardDescription>{t.hl.subtitle}{h?.as_of_month && <> · {fmt(t.hl.asOf, { m: monthLabel(h.as_of_month, locale) })}</>}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {q.isError && (isGate(q.error) ? <GateNotice error={q.error} /> : <Alert variant="danger">{errText(q.error)}</Alert>)}
        {!h ? (q.isError ? null : <Skeleton className="h-48" />) : h.status === "insufficient" ? <Insufficient h={h} /> : <Ok h={h} />}
        <p className="flex items-start gap-2 rounded-xl border border-dashed border-border px-3 py-2 text-xs text-muted" data-testid="health-disclaimer">
          <ShieldCheck className="mt-0.5 size-4 shrink-0 text-primary" />{t.hl.disclaimer}
        </p>
      </CardContent>
    </Card>
  );
}

function Insufficient({ h }: { h: Health }) {
  const { t } = useIntelT();
  return (
    <div data-testid="health-insufficient" className="space-y-3">
      <Alert variant="warning" title={t.hl.insufficient}>
        <ul className="list-disc ps-5">{h.reasons.map((r) => <li key={r}>{t.hl.reasons[r] ?? r}</li>)}</ul>
      </Alert>
      <Components comps={h.components} />
    </div>
  );
}

function Gauge({ score }: { score: number }) {
  const r = 42, c = 2 * Math.PI * r;
  return (
    <svg viewBox="0 0 100 100" className="size-32 -rotate-90" aria-hidden>
      <circle cx="50" cy="50" r={r} fill="none" stroke="var(--muted-bg)" strokeWidth="9" />
      <circle cx="50" cy="50" r={r} fill="none" strokeWidth="9" strokeLinecap="round" className={cn("stroke-current", bandTone(score))}
        strokeDasharray={`${(score / 100) * c} ${c}`} />
    </svg>
  );
}

function Ok({ h }: { h: Health }) {
  const { t } = useIntelT();
  const score = h.score ?? 0;
  return (
    <div className="space-y-5">
      <div className="flex flex-col items-center gap-5 sm:flex-row sm:items-start">
        <div className="relative grid place-items-center" data-testid="health-score" aria-label={`${t.hl.score} ${score}/100`}>
          <Gauge score={score} />
          <div className="absolute text-center">
            <p className={cn("font-display text-3xl font-bold tabular", bandTone(score))}>{score}</p>
            <p className="text-[11px] text-muted">/ 100</p>
          </div>
        </div>
        <div className="w-full min-w-0 flex-1 space-y-3">
          <Badge variant={score >= 75 ? "success" : score >= 50 ? "warning" : "danger"} data-testid="health-band">{t.hl.band[h.band ?? "fair"]}</Badge>
          <div className="grid gap-3 sm:grid-cols-3">
            <ListBox icon={<TrendingUp className="size-4 text-success" />} title={t.hl.strengths} items={h.strengths.map((c) => t.hl.comp[c] ?? c)} testId="health-strengths" />
            <ListBox icon={<TrendingDown className="size-4 text-danger" />} title={t.hl.risks} items={h.risks.map((c) => t.hl.comp[c] ?? c)} testId="health-risks" />
            <ListBox icon={<Wrench className="size-4 text-warning" />} title={t.hl.improvements} items={h.improvements.map((c) => `${t.hl.comp[c] ?? c}: ${t.hl.improve[c] ?? ""}`)} testId="health-improvements" />
          </div>
        </div>
      </div>
      <div className="grid gap-4 lg:grid-cols-2 [&>*]:min-w-0">
        <Components comps={h.components} />
        {h.history.length > 1 && <History h={h} />}
      </div>
    </div>
  );
}

function ListBox({ icon, title, items, testId }: { icon: React.ReactNode; title: string; items: string[]; testId: string }) {
  const { t } = useIntelT();
  return (
    <div className="rounded-xl bg-muted-bg/50 p-3" data-testid={testId}>
      <p className="mb-1 flex items-center gap-1.5 text-xs font-semibold">{icon}{title}</p>
      {items.length === 0 ? <p className="text-xs text-muted">{t.hl.none}</p> : (
        <ul className="space-y-0.5 text-xs">{items.map((x) => <li key={x}>{x}</li>)}</ul>
      )}
    </div>
  );
}

function fmtInput(k: string, v: string | number | null) {
  if (v === null || v === undefined) return "—";
  if (k.endsWith("_baisa") && typeof v === "number") return <Money baisa={v} />;
  if (k.endsWith("_pct")) return <bdi dir="ltr" className="tabular">{v}%</bdi>;
  return <bdi className="tabular">{String(v)}</bdi>;
}

function Components({ comps }: { comps: HealthComponent[] }) {
  const { t, fmt } = useIntelT();
  return (
    <ul className="grid gap-2 sm:grid-cols-2" data-testid="health-components">
      {comps.map((c) => (
        <li key={c.code} className="rounded-xl border border-border p-3" data-testid={`comp-${c.code}`}>
          <details>
            <summary className="cursor-pointer list-none">
              <div className="flex items-center justify-between gap-2 text-sm">
                <span className="font-medium">{t.hl.comp[c.code] ?? c.code} <span className="text-xs text-muted">· {fmt(t.hl.weight, { w: c.weight })}</span></span>
                <span className={cn("font-display font-bold tabular", bandTone(c.score))}>{c.available ? c.score : "—"}</span>
              </div>
              <div className="mt-1.5 h-1.5 rounded-full bg-muted-bg">
                {c.available && <div className={cn("h-1.5 rounded-full", barTone(c.score))} style={{ width: `${c.score}%` }} />}
              </div>
              {!c.available && <p className="mt-1 text-xs text-muted">{t.hl.compReason[c.reason ?? ""] ?? c.reason}</p>}
            </summary>
            <p className="mt-2 text-xs text-muted">{t.hl.compHelp[c.code]}</p>
            {Object.keys(c.inputs).length > 0 && (
              <dl className="mt-2 space-y-0.5 text-xs">
                {Object.entries(c.inputs).map(([k, v]) => (
                  <div key={k} className="flex justify-between gap-3"><dt className="text-muted">{t.hl.inputLabels[k] ?? k}</dt><dd>{fmtInput(k, v)}</dd></div>
                ))}
              </dl>
            )}
          </details>
        </li>
      ))}
    </ul>
  );
}

function History({ h }: { h: Health }) {
  const { t, locale } = useIntelT();
  const [table, setTable] = React.useState(false);
  const rows = h.history.map((x) => ({ ...x, label: monthLabel(x.month, locale) }));
  return (
    <div data-testid="health-history">
      <div className="mb-2 flex items-center justify-between">
        <p className="text-sm font-semibold">{t.hl.history}</p>
        <ViewToggle table={table} setTable={setTable} />
      </div>
      {table ? (
        <Table>
          <THead><TR><TH>{t.fc.table.month}</TH><TH>{t.hl.score}</TH></TR></THead>
          <TBody>{h.history.map((x) => <TR key={x.month}><TD><bdi className="tabular">{x.month}</bdi></TD><TD className="tabular">{x.score ?? "—"}</TD></TR>)}</TBody>
        </Table>
      ) : (
        <div className="h-44" role="img" aria-label={`${t.hl.historyLabel}: ${h.history.map((x) => `${x.month} ${x.score ?? "—"}`).join(", ")}`}>
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={rows} margin={{ top: 8, right: 8, left: 8, bottom: 0 }}>
              <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
              <XAxis dataKey="label" reversed={locale === "ar"} tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: "var(--muted)" }} />
              <YAxis domain={[0, 105]} ticks={[0, 50, 75, 100]} orientation={locale === "ar" ? "right" : "left"} tickLine={false} axisLine={false} width={32} tick={{ fontSize: 11, fill: "var(--muted)" }} />
              <Tooltip content={({ active, payload }) => {
                const p = active && (payload?.[0]?.payload as (typeof rows)[number] | undefined);
                if (!p) return null;
                return <div className="rounded-xl border border-border bg-card px-3 py-2 text-xs shadow-lg"><p className="font-semibold"><bdi className="tabular">{p.month}</bdi></p><p>{t.hl.score}: <b className="tabular">{p.score ?? "—"}</b></p></div>;
              }} />
              <Line type="monotone" dataKey="score" stroke="var(--chart-in)" strokeWidth={2} dot={{ r: 3 }} connectNulls={false} animationDuration={500} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}
