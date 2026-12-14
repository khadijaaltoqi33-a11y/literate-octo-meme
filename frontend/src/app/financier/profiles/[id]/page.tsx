"use client";
import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ArrowRight, Download, Landmark, Loader2, MessageSquarePlus, ShieldCheck } from "lucide-react";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/misc";
import { useErrorText } from "@/components/finance/ui";
import { PortalFrame } from "@/components/layout/portal-frame";
import { PassportView, PolicyNotice } from "@/components/p5/passport-view";
import { api, apiDownload, ApiError } from "@/lib/api";
import type { FinProfile } from "@/lib/portals";
import { cn } from "@/lib/utils";
import { useP5 } from "@/messages/p5";

export default function FinancierProfilePage() {
  const { t } = useP5();
  return (
    <PortalFrame portal="financier" icon={Landmark} title={t.fin.title}>
      <Profile />
    </PortalFrame>
  );
}

function Profile() {
  const { id } = useParams<{ id: string }>();
  const { t, fmt, L, date, m } = useP5();
  const errText = useErrorText();
  const q = useQuery({ queryKey: ["fin-profile", id], queryFn: () => api<FinProfile>(`/financier/profiles/${id}`), retry: false });
  const [dl, setDl] = React.useState(false);
  const back = (
    <Button asChild variant="ghost" size="sm"><Link href="/financier"><ArrowRight className="size-4 ltr:rotate-180" />{t.fin.backToList}</Link></Button>
  );
  if (q.isError) {
    const gone = q.error instanceof ApiError && [404, 410].includes(q.error.status);
    return <div className="space-y-3">{back}<Alert variant="danger" title={gone ? t.fin.gone : undefined} data-testid="fin-profile-denied">{errText(q.error)}</Alert></div>;
  }
  const d = q.data;
  if (!d) return <Skeleton className="h-96" />;
  const c = d.card;
  const download = async () => {
    setDl(true);
    try { await apiDownload(`/financier/profiles/${id}/pdf`, "dafter-shared-passport.pdf"); }
    catch (e) { toast.error(errText(e)); } finally { setDl(false); }
  };
  return (
    <div className="space-y-5" data-testid="fin-profile">
      {back}
      <PolicyNotice />
      <Card>
        <CardContent className="flex flex-wrap items-center gap-x-6 gap-y-3 p-5 text-sm">
          <div>
            <p className="font-display text-xl font-bold text-brand">{c.business.name}</p>
            <p className="text-muted">{m.categories[c.business.sector] ?? c.business.sector} · {m.wilayats[c.business.wilayat] ?? c.business.wilayat}</p>
          </div>
          <div><p className="text-xs text-muted">{t.pp.reportPeriod}</p><p className="font-semibold tabular">{c.period.from} → {c.period.to}</p></div>
          <div><p className="text-xs text-muted">{t.fin.sharedAt}</p><p className="font-semibold">{date(c.shared_at, true)}</p></div>
          <div><p className="text-xs text-muted">{t.share.expires_at}</p><p className="font-semibold">{date(c.expires_at, true)}</p></div>
          <div><p className="text-xs text-muted">{t.common.code}</p><p className="font-mono font-semibold">{d.code}</p></div>
          <Badge variant={d.integrity ? "success" : "danger"} data-testid="fin-integrity"><ShieldCheck className="size-3" />{d.integrity ? t.common.integrityOk : t.common.integrityBad}</Badge>
          {c.is_demo && <Badge variant="gold">{t.common.demo}</Badge>}
          <Button variant="secondary" size="sm" className="ms-auto" onClick={download} disabled={dl} data-testid="fin-pdf">
            {dl ? <Loader2 className="size-4 animate-spin" /> : <Download className="size-4" />}{t.fin.downloadPdf}</Button>
        </CardContent>
      </Card>
      {(c.purpose || d.snapshot.share) && (
        <p className="text-xs text-muted">
          {c.purpose && <>{t.fin.purpose}: {c.purpose} · </>}
          {d.snapshot.share && <>{t.share.receiver}: {L(d.snapshot.share.organization)} · {t.fin.consentRef}: <span className="font-mono">{d.snapshot.share.consent_id.slice(0, 8)}</span></>}
        </p>
      )}
      <PassportView snap={d.snapshot} showNotShared />
      <RequestForm p={d} />
      {d.requests.length > 0 && (
        <Card>
          <CardHeader><CardTitle className="text-base">{t.fin.requests}</CardTitle></CardHeader>
          <CardContent>
            <ul className="divide-y divide-border">
              {d.requests.map((r) => (
                <li key={r.id} className="flex flex-wrap items-center gap-2 py-3 text-sm" data-testid="fin-request">
                  {r.items.map((i) => <Badge key={i} variant="outline">{t.req.items[i] ?? i}</Badge>)}
                  <Badge variant={r.status === "open" ? "gold" : r.status === "answered" ? "success" : "neutral"}>{t.req.status[r.status]}</Badge>
                  <span className="ms-auto text-xs text-muted">{date(r.created_at, true)}</span>
                  {r.message && <p className="basis-full text-muted">{r.message}</p>}
                  {r.response && <p className="basis-full rounded-xl bg-mint/40 px-3 py-2">{r.response}</p>}
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}
      <p className="text-center text-xs text-muted">{fmt(t.pp.monthsCount, { n: c.period.months })}</p>
    </div>
  );
}

function RequestForm({ p }: { p: FinProfile }) {
  const { t } = useP5();
  const qc = useQueryClient();
  const errText = useErrorText();
  const [items, setItems] = React.useState<string[]>([]);
  const [message, setMessage] = React.useState("");
  const send = useMutation({
    mutationFn: () => api(`/financier/profiles/${p.card.grant_id}/requests`, { method: "POST", body: { items, message } }),
    onSuccess: () => {
      setItems([]); setMessage("");
      qc.invalidateQueries({ queryKey: ["fin-profile", p.card.grant_id] });
      toast.success(t.fin.sent);
    },
  });
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base"><MessageSquarePlus className="size-5 text-primary" />{t.fin.request}</CardTitle>
        <CardDescription>{t.fin.requestHint}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <fieldset>
          <legend className="mb-2 text-sm font-medium">{t.fin.items}</legend>
          <div className="flex flex-wrap gap-2">
            {p.info_items.map((i) => (
              <label key={i} className={cn("flex min-h-10 cursor-pointer items-center gap-2 rounded-full border px-3 text-sm", items.includes(i) ? "border-primary bg-mint/50" : "border-border")}>
                <input type="checkbox" className="size-4 accent-[var(--primary)]" checked={items.includes(i)} data-testid={`req-item-${i}`}
                  onChange={() => setItems((s) => (s.includes(i) ? s.filter((x) => x !== i) : [...s, i]))} />
                {t.req.items[i] ?? i}
              </label>
            ))}
          </div>
        </fieldset>
        <Textarea value={message} onChange={(e) => setMessage(e.target.value)} maxLength={1000} placeholder={t.fin.message} aria-label={t.fin.message} />
        {send.isError && <Alert variant="danger">{errText(send.error)}</Alert>}
        <Button onClick={() => send.mutate()} disabled={items.length === 0 || send.isPending} data-testid="req-send">
          {send.isPending && <Loader2 className="size-4 animate-spin" />}{t.fin.send}</Button>
      </CardContent>
    </Card>
  );
}
