"use client";
import { demoEvent } from "@/lib/demo";
import * as React from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  Ban, CheckCircle2, ClipboardCopy, Download, Eye, FileCheck2, History, Inbox, Link2, Loader2, Lock, Send, ShieldCheck, Share2,
} from "lucide-react";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { Chip, Skeleton } from "@/components/ui/misc";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { Select, useErrorText } from "@/components/finance/ui";
import { PassportView } from "@/components/p5/passport-view";
import { GateNotice, isGate } from "@/components/p5/upgrade";
import { api, apiDownload, ApiError } from "@/lib/api";
import { useBiz } from "@/lib/finance";
import {
  SECTIONS, type Grant, type InfoRequest, type PassportDetail, type PassportOverview, type Preview, type SectionKey, type SharesOut,
} from "@/lib/portals";
import { cn } from "@/lib/utils";
import { useP5 } from "@/messages/p5";

type Tab = "preview" | "share" | "access" | "requests";

export default function Page() {
  return <React.Suspense><PassportPage /></React.Suspense>;
}

function PassportPage() {
  const { t, fmt } = useP5();
  const { id, base } = useBiz();
  const sp = useSearchParams();
  const highlight = sp.get("request");
  const [tab, setTab] = React.useState<Tab>(highlight ? "requests" : "preview");
  const ov = useQuery({ queryKey: ["passport", id], queryFn: () => api<PassportOverview>(`${base}/passport`), enabled: !!id, retry: (n, e) => !isGate(e) && n < 2 });
  const [selected, setSelected] = React.useState<string | null>(null);
  const versions = React.useMemo(() => [...(ov.data?.passports ?? [])].sort((a, b) => b.version - a.version), [ov.data]);
  const pid = selected ?? versions[0]?.id ?? null;
  const gated = ov.isError && isGate(ov.error);

  return (
    <div className="space-y-6 animate-fade-up">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold text-brand"><ShieldCheck className="size-6 text-primary" />{t.pp.title}</h1>
          <p className="mt-1 max-w-3xl text-sm text-muted">{t.pp.subtitle}</p>
        </div>
      </header>

      {gated ? <GateNotice error={ov.error} /> : (
        <>
          <Generator overview={ov.data} onGenerated={(p) => setSelected(p)} />
          {versions.length > 0 && (
            <div className="flex flex-wrap items-center gap-2" data-testid="pp-versions">
              <span className="text-sm text-muted">{t.pp.versions}:</span>
              {versions.map((v) => (
                <Chip key={v.id} selected={v.id === pid} onClick={() => setSelected(v.id)} className="min-h-9 px-3 text-xs">
                  {fmt(t.pp.version, { v: v.version })} · {v.period_from.slice(0, 7)} → {v.period_to.slice(0, 7)}
                </Chip>
              ))}
            </div>
          )}
        </>
      )}

      <nav className="flex gap-1 overflow-x-auto rounded-2xl border border-border bg-card p-1" role="tablist">
        {(["preview", "share", "access", "requests"] as Tab[]).map((k) => (
          <button key={k} role="tab" aria-selected={tab === k} data-testid={`pp-tab-${k}`} onClick={() => setTab(k)}
            className={cn("min-h-10 flex-1 whitespace-nowrap rounded-xl px-3 text-sm transition-colors", tab === k ? "bg-primary font-semibold text-primary-fg" : "text-muted hover:bg-muted-bg")}>
            {t.pp.tabs[k]}
          </button>
        ))}
      </nav>

      {tab === "preview" && (gated ? null : pid ? <PreviewTab pid={pid} /> : ov.isLoading ? <Skeleton className="h-64" /> : <EmptyState />)}
      {tab === "share" && <ShareTab overview={ov.data} pid={gated ? null : pid} />}
      {tab === "access" && <AccessTab />}
      {tab === "requests" && <RequestsTab highlight={highlight} />}
    </div>
  );
}

function EmptyState() {
  const { t } = useP5();
  return <Card className="border-dashed"><CardContent className="p-8 text-center text-sm text-muted" data-testid="pp-empty">{t.pp.empty}</CardContent></Card>;
}

function Generator({ overview, onGenerated }: { overview?: PassportOverview; onGenerated: (id: string) => void }) {
  const { t, fmt } = useP5();
  const { id, base } = useBiz();
  const qc = useQueryClient();
  const errText = useErrorText();
  const [months, setMonths] = React.useState(12);
  const gen = useMutation({
    mutationFn: () => api<PassportDetail>(`${base}/passport`, { method: "POST", body: { months } }),
    onSuccess: (p) => {
      qc.setQueryData(["passport-detail", p.id], p);
      qc.invalidateQueries({ queryKey: ["passport", id] });
      onGenerated(p.id);
      toast.success(fmt(t.pp.generated, { v: p.version }));
      demoEvent("passport");
    },
  });
  const insufficient = gen.error instanceof ApiError && gen.error.body.code === "passport_insufficient_data";
  return (
    <Card>
      <CardContent className="flex flex-wrap items-end gap-4 p-5">
        <div>
          <p className="mb-2 text-sm font-medium">{t.pp.period}</p>
          <div className="flex flex-wrap gap-2">
            {(overview?.periods ?? [6, 12, 24]).map((n) => (
              <Chip key={n} selected={months === n} onClick={() => setMonths(n)} data-testid={`pp-period-${n}`}>{fmt(t.pp.periodN, { n })}</Chip>
            ))}
          </div>
        </div>
        <Button onClick={() => gen.mutate()} disabled={gen.isPending || !overview} data-testid="pp-generate" className="ms-auto">
          {gen.isPending ? <Loader2 className="size-4 animate-spin" /> : <FileCheck2 className="size-4" />}{gen.isPending ? t.pp.generating : t.pp.generate}
        </Button>
        {gen.isError && <Alert variant={insufficient ? "warning" : "danger"} className="basis-full">{insufficient ? t.pp.insufficient : errText(gen.error)}</Alert>}
      </CardContent>
    </Card>
  );
}

function PreviewTab({ pid }: { pid: string }) {
  const { t, date, fmt } = useP5();
  const { base } = useBiz();
  const errText = useErrorText();
  const q = useQuery({ queryKey: ["passport-detail", pid], queryFn: () => api<PassportDetail>(`${base}/passport/${pid}`) });
  const [dl, setDl] = React.useState<string | null>(null);
  const download = async (lang: "ar" | "en") => {
    setDl(lang);
    try { await apiDownload(`${base}/passport/${pid}/pdf?lang=${lang}`, `dafter-passport-${lang}.pdf`); }
    catch (e) { toast.error(errText(e)); } finally { setDl(null); }
  };
  if (q.isError) return isGate(q.error) ? <GateNotice error={q.error} /> : <Alert variant="danger">{errText(q.error)}</Alert>;
  const p = q.data;
  if (!p) return <Skeleton className="h-96" />;
  return (
    <div className="space-y-4" data-testid="pp-preview">
      <Card>
        <CardContent className="flex flex-wrap items-center gap-x-6 gap-y-3 p-5 text-sm">
          <div><p className="text-xs text-muted">{t.pp.reportPeriod}</p><p className="font-semibold tabular">{p.period_from} → {p.period_to}</p>
            <p className="text-xs text-muted">{fmt(t.pp.monthsCount, { n: p.months })}</p></div>
          <div><p className="text-xs text-muted">{t.pp.generatedAt}</p><p className="font-semibold">{date(p.generated_at, true)}</p></div>
          <div><p className="text-xs text-muted">{t.common.code}</p><p className="font-mono font-semibold tracking-wider" data-testid="pp-code">{p.code}</p></div>
          <Badge variant={p.integrity ? "success" : "danger"}>{p.integrity ? t.common.integrityOk : t.common.integrityBad}</Badge>
          {p.snapshot.is_demo && <Badge variant="gold">{t.common.demo}</Badge>}
          <div className="ms-auto flex flex-wrap gap-2">
            <Button variant="secondary" size="sm" onClick={() => download("ar")} disabled={!!dl} data-testid="pp-pdf-ar">
              {dl === "ar" ? <Loader2 className="size-4 animate-spin" /> : <Download className="size-4" />}{t.common.pdfAr}</Button>
            <Button variant="secondary" size="sm" onClick={() => download("en")} disabled={!!dl} data-testid="pp-pdf-en">
              {dl === "en" ? <Loader2 className="size-4 animate-spin" /> : <Download className="size-4" />}{t.common.pdfEn}</Button>
            <Button asChild variant="ghost" size="sm"><Link href={`/verify?code=${p.code}`} target="_blank"><ShieldCheck className="size-4" />{t.pp.verifyAt}</Link></Button>
          </div>
        </CardContent>
      </Card>
      <PassportView snap={p.snapshot} />
    </div>
  );
}

// ---------------------------------------------------------------------------------------------------- sharing
function ShareTab({ overview, pid }: { overview?: PassportOverview; pid: string | null }) {
  const { t } = useP5();
  return (
    <div className="space-y-6">
      {overview && pid && (overview.sharing_enabled ? <ShareWizard overview={overview} pid={pid} /> : <Alert variant="warning">{t.share.disabled}</Alert>)}
      <GrantsList />
    </div>
  );
}

function ShareWizard({ overview, pid }: { overview: PassportOverview; pid: string }) {
  const { t, fmt, L, date } = useP5();
  const { id, base } = useBiz();
  const qc = useQueryClient();
  const errText = useErrorText();
  const [org, setOrg] = React.useState(overview.organizations[0]?.id ?? "");
  const [sections, setSections] = React.useState<SectionKey[]>(["profile", "revenue", "expenses", "profit", "cash_flow", "indicators"]);
  const [days, setDays] = React.useState(String(overview.share_default_days));
  const [purpose, setPurpose] = React.useState("");
  const [preview, setPreview] = React.useState<Preview | null>(null);
  const [accepted, setAccepted] = React.useState(false);
  const [created, setCreated] = React.useState<Grant | null>(null);
  const body = { organization_id: org, sections, days: Number(days), purpose };

  const pv = useMutation({
    mutationFn: () => api<Preview>(`${base}/passport/${pid}/share/preview`, { method: "POST", body }),
    onSuccess: (p) => { setPreview(p); setAccepted(false); },
  });
  const create = useMutation({
    mutationFn: () => api<Grant>(`${base}/passport/${pid}/shares`, { method: "POST", body: { ...body, accepted, preview_digest: preview!.preview_digest } }),
    onSuccess: (g) => {
      setCreated(g); setPreview(null);
      qc.invalidateQueries({ queryKey: ["shares", id] });
      toast.success(t.share.created);
    },
  });
  const toggle = (k: SectionKey) => k !== "profile" && setSections((s) => (s.includes(k) ? s.filter((x) => x !== k) : [...s, k]));
  const daysOk = /^\d+$/.test(days) && Number(days) >= 1 && Number(days) <= overview.share_max_days;

  if (overview.organizations.length === 0) return <Alert variant="info">{t.share.noOrgs}</Alert>;

  if (created?.link) {
    return (
      <Card data-testid="share-created" className="border-success/40">
        <CardHeader><CardTitle className="flex items-center gap-2"><CheckCircle2 className="size-5 text-success" />{t.share.step3}</CardTitle></CardHeader>
        <CardContent className="space-y-3">
          <Alert variant="warning">{t.share.linkOnce}</Alert>
          <div className="flex gap-2">
            <Input readOnly value={created.link} dir="ltr" className="font-mono text-xs" data-testid="share-link" onFocus={(e) => e.currentTarget.select()} />
            <Button variant="secondary" onClick={() => navigator.clipboard?.writeText(created.link!).then(() => toast.success(t.common.copied))}>
              <ClipboardCopy className="size-4" />{t.common.copy}</Button>
          </div>
          <p className="text-sm text-muted">{L(created.organization.name)} · {fmt(t.share.expires, { d: date(created.expires_at, true) })}</p>
          <Button onClick={() => setCreated(null)}>{t.share.done}</Button>
        </CardContent>
      </Card>
    );
  }

  if (preview) {
    return (
      <Card data-testid="share-review" className="border-primary/40">
        <CardHeader>
          <CardTitle className="flex items-center gap-2"><Eye className="size-5 text-primary" />{t.share.step2}</CardTitle>
          <CardDescription>{t.share.subtitle}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-3 md:grid-cols-3">
            <div className="rounded-2xl bg-muted-bg/60 p-4"><p className="text-xs text-muted">{t.share.receiver}</p>
              <p className="mt-1 font-semibold" data-testid="review-org">{L(preview.organization.name)}</p></div>
            <div className="rounded-2xl bg-muted-bg/60 p-4"><p className="text-xs text-muted">{t.share.period}</p>
              <p className="mt-1 font-semibold">{fmt(t.common.days, { n: preview.days })}</p>
              <p className="text-xs text-muted">{fmt(t.share.expires, { d: date(preview.expires_at, true) })}</p></div>
            <div className="rounded-2xl bg-muted-bg/60 p-4"><p className="text-xs text-muted">{t.pp.reportPeriod}</p>
              <p className="mt-1 font-semibold tabular">{preview.passport.period_from} → {preview.passport.period_to}</p></div>
          </div>
          <div className="grid gap-3 md:grid-cols-2">
            <div className="rounded-2xl border border-success/40 p-4" data-testid="review-shared">
              <p className="mb-2 font-semibold text-success">{t.share.willShare}</p>
              <ul className="space-y-1 text-sm">{preview.sections.map((k) => <li key={k} className="flex items-center gap-2"><CheckCircle2 className="size-4 text-success" />{t.sections[k]}</li>)}</ul>
            </div>
            <div className="rounded-2xl border border-border p-4" data-testid="review-not-shared">
              <p className="mb-2 font-semibold text-muted">{t.share.wontShare}</p>
              <ul className="space-y-1 text-sm text-muted">{preview.not_shared.length ? preview.not_shared.map((k) => <li key={k} className="flex items-center gap-2"><Ban className="size-4" />{t.sections[k]}</li>) : <li>—</li>}</ul>
            </div>
          </div>
          <details className="rounded-2xl border border-border p-4">
            <summary className="cursor-pointer text-sm font-medium text-primary">{t.share.fullPreview}</summary>
            <div className="mt-4"><PassportView snap={preview.snapshot} showNotShared /></div>
          </details>
          <div className="rounded-2xl border border-accent/40 bg-accent-bg/50 p-4">
            <p className="mb-1 text-xs font-semibold text-accent-ink">{t.share.consentTitle} ({preview.consent_version})</p>
            <p className="text-sm leading-7" data-testid="consent-text">{L(preview.consent_text)}</p>
          </div>
          <label className="flex items-start gap-3 text-sm">
            <input type="checkbox" className="mt-1 size-4 accent-[var(--primary)]" checked={accepted} onChange={(e) => setAccepted(e.target.checked)} data-testid="consent-accept" />
            <span>{t.share.accept}</span>
          </label>
          {create.isError && <Alert variant="danger">{errText(create.error)}</Alert>}
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => create.mutate()} disabled={!accepted || create.isPending} data-testid="consent-confirm">
              {create.isPending ? <Loader2 className="size-4 animate-spin" /> : <Lock className="size-4" />}{t.share.confirm}</Button>
            <Button variant="ghost" onClick={() => setPreview(null)}>{t.common.back}</Button>
          </div>
        </CardContent>
      </Card>
    );
  }

  return (
    <Card data-testid="share-form">
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><Share2 className="size-5 text-primary" />{t.share.title}</CardTitle>
        <CardDescription>{t.share.subtitle}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <p className="text-sm font-medium">{t.share.step1}</p>
        <Field id="share-org" label={t.share.org} hint={t.share.orgHint}>
          <Select id="share-org" value={org} onChange={(e) => setOrg(e.target.value)} data-testid="share-org">
            {overview.organizations.map((o) => <option key={o.id} value={o.id}>{L(o.name)}</option>)}
          </Select>
        </Field>
        <fieldset>
          <legend className="mb-2 text-sm font-medium">{t.share.sections}</legend>
          <div className="grid gap-2 sm:grid-cols-2">
            {SECTIONS.map((k) => (
              <label key={k} className={cn("flex min-h-11 items-center gap-3 rounded-xl border px-3 text-sm", sections.includes(k) ? "border-primary/60 bg-mint/40" : "border-border")}>
                <input type="checkbox" className="size-4 accent-[var(--primary)]" checked={sections.includes(k)} disabled={k === "profile"}
                  onChange={() => toggle(k)} data-testid={`share-sec-${k}`} />
                {t.sections[k]}{k === "profile" && <Lock className="ms-auto size-3.5 text-muted" aria-label={t.share.profileLocked} />}
              </label>
            ))}
          </div>
          <p className="mt-1 text-xs text-muted">{t.share.profileLocked}</p>
        </fieldset>
        <div className="grid gap-4 sm:grid-cols-[10rem_1fr]">
          <Field id="share-days" label={t.share.days} hint={fmt(t.share.daysHint, { max: overview.share_max_days })} error={daysOk ? undefined : fmt(t.share.daysHint, { max: overview.share_max_days })}>
            <Input id="share-days" inputMode="numeric" value={days} onChange={(e) => setDays(e.target.value.replace(/[^\d]/g, ""))} data-testid="share-days" />
          </Field>
          <Field id="share-purpose" label={t.share.purpose}>
            <Input id="share-purpose" value={purpose} maxLength={200} placeholder={t.share.purposePh} onChange={(e) => setPurpose(e.target.value)} />
          </Field>
        </div>
        {pv.isError && <Alert variant="danger">{errText(pv.error)}</Alert>}
        <Button onClick={() => pv.mutate()} disabled={!org || !daysOk || pv.isPending} data-testid="share-review-btn">
          {pv.isPending ? <Loader2 className="size-4 animate-spin" /> : <Eye className="size-4" />}{t.share.review}</Button>
      </CardContent>
    </Card>
  );
}

function useShares() {
  const { id, base } = useBiz();
  return useQuery({ queryKey: ["shares", id], queryFn: () => api<SharesOut>(`${base}/shares`), enabled: !!id });
}

const STATUS_VARIANT = { active: "success", expired: "neutral", revoked: "danger" } as const;

function GrantsList() {
  const { t, fmt, L, date } = useP5();
  const { id, base } = useBiz();
  const qc = useQueryClient();
  const errText = useErrorText();
  const q = useShares();
  const [target, setTarget] = React.useState<Grant | null>(null);
  const revoke = useMutation({
    mutationFn: (g: Grant) => api<Grant>(`${base}/shares/${g.id}/revoke`, { method: "POST" }),
    onSuccess: () => { setTarget(null); qc.invalidateQueries({ queryKey: ["shares", id] }); toast.success(t.share.revoked); },
  });
  return (
    <>
      <Card>
        <CardHeader><CardTitle className="flex items-center gap-2"><Link2 className="size-5 text-primary" />{t.share.grants}</CardTitle></CardHeader>
        <CardContent>
          {q.isError ? <Alert variant="danger">{errText(q.error)}</Alert> : !q.data ? <Skeleton className="h-24" /> : q.data.shares.length === 0 ? (
            <p className="text-sm text-muted" data-testid="grants-empty">{t.share.noGrants}</p>
          ) : (
            <ul className="divide-y divide-border" data-testid="grants-list">
              {q.data.shares.map((g) => (
                <li key={g.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3" data-testid={`grant-${g.status}`}>
                  <div className="min-w-48 flex-1">
                    <p className="font-semibold">{L(g.organization.name)}</p>
                    <p className="text-xs text-muted">{g.sections.map((k) => t.sections[k]).join(" · ")}</p>
                    {g.purpose && <p className="text-xs text-muted">{g.purpose}</p>}
                  </div>
                  <div className="text-xs text-muted">
                    <p>{t.share.created_at}: {date(g.created_at)}</p>
                    <p>{t.share.expires_at}: {date(g.expires_at, true)}</p>
                  </div>
                  <div className="text-xs text-muted">
                    <p>{t.share.accesses}: <span className="tabular">{g.accesses ?? 0}</span></p>
                    <p>{t.share.lastAccess}: {date(g.last_access_at ?? null, true)}</p>
                  </div>
                  <Badge variant={STATUS_VARIANT[g.status]}>{t.share.status[g.status]}</Badge>
                  {g.status === "active" && (
                    <Button variant="danger" size="sm" onClick={() => setTarget(g)} data-testid="grant-revoke"><Ban className="size-4" />{t.share.revoke}</Button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
      {q.data && q.data.consents.length > 0 && (
        <Card>
          <CardHeader><CardTitle className="flex items-center gap-2 text-base"><History className="size-5 text-primary" />{t.share.consents}</CardTitle></CardHeader>
          <CardContent>
            <Table data-testid="consent-log">
              <THead><TR><TH>{t.access.when}</TH><TH>{t.common.status}</TH><TH>{t.share.consentType}</TH><TH>{t.share.consentTitle}</TH></TR></THead>
              <TBody>{q.data.consents.map((c) => (
                <TR key={c.id}><TD>{date(c.created_at, true)}</TD>
                  <TD><Badge variant={c.granted ? "success" : "danger"}>{c.granted ? t.share.consentGranted : t.share.consentRevoked}</Badge></TD>
                  <TD>{c.type === "aggregate_analytics" ? t.share.typeAggregate : t.share.typeShare}</TD>
                  <TD className="font-mono text-xs">{c.version}</TD></TR>
              ))}</TBody>
            </Table>
          </CardContent>
        </Card>
      )}
      <Dialog open={!!target} onOpenChange={(o) => !o && setTarget(null)}>
        <DialogContent closeLabel={t.common.close}>
          <DialogHeader>
            <DialogTitle>{target && fmt(t.share.revokeQ, { org: L(target.organization.name) })}</DialogTitle>
            <DialogDescription>{t.share.revokeBody}</DialogDescription>
          </DialogHeader>
          {revoke.isError && <Alert variant="danger">{errText(revoke.error)}</Alert>}
          <DialogFooter>
            <Button variant="ghost" onClick={() => setTarget(null)}>{t.common.cancel}</Button>
            <Button variant="danger" onClick={() => target && revoke.mutate(target)} disabled={revoke.isPending} data-testid="grant-revoke-confirm">
              {revoke.isPending && <Loader2 className="size-4 animate-spin" />}{t.share.revoke}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

function AccessTab() {
  const { t, L, date } = useP5();
  const errText = useErrorText();
  const q = useShares();
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><History className="size-5 text-primary" />{t.access.title}</CardTitle>
        <CardDescription>{t.access.subtitle}</CardDescription>
      </CardHeader>
      <CardContent>
        {q.isError ? <Alert variant="danger">{errText(q.error)}</Alert> : !q.data ? <Skeleton className="h-24" /> : q.data.access.length === 0 ? (
          <p className="text-sm text-muted">{t.access.empty}</p>
        ) : (
          <Table data-testid="access-log">
            <THead><TR><TH>{t.access.when}</TH><TH>{t.common.actions}</TH><TH>{t.access.org}</TH><TH>{t.access.who}</TH></TR></THead>
            <TBody>{q.data.access.map((a) => (
              <TR key={a.id} data-testid={`access-${a.action}`}>
                <TD className="whitespace-nowrap">{date(a.occurred_at, true)}</TD>
                <TD><Badge variant={a.action.startsWith("denied") ? "danger" : a.action === "info_requested" ? "gold" : "neutral"}>{t.access.actions[a.action] ?? a.action}</Badge></TD>
                <TD>{L(a.organization)}</TD><TD className="text-muted">{a.actor ?? "—"}</TD>
              </TR>
            ))}</TBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}

function RequestsTab({ highlight }: { highlight: string | null }) {
  const { t, fmt, L, date } = useP5();
  const { id, base } = useBiz();
  const errText = useErrorText();
  const q = useQuery({ queryKey: ["info-requests", id], queryFn: () => api<{ requests: InfoRequest[] }>(`${base}/info-requests`), enabled: !!id });
  return (
    <Card>
      <CardHeader><CardTitle className="flex items-center gap-2"><Inbox className="size-5 text-primary" />{t.req.title}</CardTitle></CardHeader>
      <CardContent className="space-y-3">
        {q.isError ? <Alert variant="danger">{errText(q.error)}</Alert> : !q.data ? <Skeleton className="h-24" /> : q.data.requests.length === 0 ? (
          <p className="text-sm text-muted">{t.req.empty}</p>
        ) : q.data.requests.map((r) => (
          <div key={r.id} data-testid="info-request" className={cn("rounded-2xl border p-4", r.id === highlight ? "border-accent ring-2 ring-accent/30" : "border-border")}>
            <div className="flex flex-wrap items-center gap-2">
              <p className="font-semibold">{fmt(t.req.from, { org: L(r.organization?.name) })}</p>
              <Badge variant={r.status === "open" ? "gold" : r.status === "answered" ? "success" : "neutral"}>{t.req.status[r.status]}</Badge>
              <span className="ms-auto text-xs text-muted">{date(r.created_at, true)}</span>
            </div>
            <div className="mt-2 flex flex-wrap gap-1.5">{r.items.map((i) => <Badge key={i} variant="outline">{t.req.items[i] ?? i}</Badge>)}</div>
            {r.message && <p className="mt-2 rounded-xl bg-muted-bg/60 px-3 py-2 text-sm">{r.message}</p>}
            {r.response && <p className="mt-2 text-sm"><span className="text-muted">{t.req.response}: </span>{r.response}</p>}
            {r.status === "open" && <Respond r={r} base={base!} bizId={id!} />}
          </div>
        ))}
      </CardContent>
    </Card>
  );
}

function Respond({ r, base, bizId }: { r: InfoRequest; base: string; bizId: string }) {
  const { t } = useP5();
  const qc = useQueryClient();
  const errText = useErrorText();
  const [text, setText] = React.useState("");
  const send = useMutation({
    mutationFn: (status: "answered" | "declined") => api(`${base}/info-requests/${r.id}/respond`, { method: "POST", body: { status, response: text } }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["info-requests", bizId] }); toast.success(t.req.sent); },
  });
  return (
    <div className="mt-3 space-y-2">
      <Textarea value={text} onChange={(e) => setText(e.target.value)} maxLength={2000} placeholder={t.req.responsePh} aria-label={t.req.response} data-testid="respond-text" />
      {send.isError && <Alert variant="danger">{errText(send.error)}</Alert>}
      <div className="flex gap-2">
        <Button size="sm" onClick={() => send.mutate("answered")} disabled={!text.trim() || send.isPending} data-testid="respond-send"><Send className="size-4" />{t.req.answer}</Button>
        <Button size="sm" variant="ghost" onClick={() => send.mutate("declined")} disabled={!text.trim() || send.isPending}>{t.req.decline}</Button>
      </div>
    </div>
  );
}
