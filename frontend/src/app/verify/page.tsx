"use client";
import * as React from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { CheckCircle2, FileUp, Loader2, SearchCheck, XCircle } from "lucide-react";
import { Logo } from "@/components/brand/logo";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useErrorText } from "@/components/finance/ui";
import { api, apiUpload } from "@/lib/api";
import type { Bi, Period } from "@/lib/portals";
import { useP5 } from "@/messages/p5";

type VerifyOut = {
  found: boolean; valid_signature?: boolean; kind?: "passport" | "share"; code?: string; issued_at?: string; period?: Period;
  sections?: string[]; is_demo?: boolean; share_status?: "active" | "expired" | "revoked" | null; data_basis?: string; note?: Bi;
  pdf_matches?: boolean;
};

export default function Page() {
  return <React.Suspense><VerifyPage /></React.Suspense>;
}

/** Public: returns document metadata only (never financial figures). */
function VerifyPage() {
  const { t } = useP5();
  const sp = useSearchParams();
  const errText = useErrorText();
  const [code, setCode] = React.useState(sp.get("code") ?? "");
  const [res, setRes] = React.useState<VerifyOut | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<string | null>(null);
  const fileRef = React.useRef<HTMLInputElement>(null);

  const run = React.useCallback(async (fn: () => Promise<VerifyOut>) => {
    setBusy(true); setErr(null); setRes(null);
    try { setRes(await fn()); } catch (e) { setErr(errText(e)); } finally { setBusy(false); }
  }, [errText]);
  const byCode = React.useCallback((c: string) => run(() => api<VerifyOut>(`/verify?code=${encodeURIComponent(c.trim())}`)), [run]);
  const first = React.useRef(true);
  React.useEffect(() => {
    const c = sp.get("code");
    if (first.current && c) { first.current = false; void byCode(c); }
  }, [sp, byCode]);

  return (
    <main className="mx-auto max-w-2xl space-y-6 px-4 py-10">
      <Link href="/"><Logo /></Link>
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2"><SearchCheck className="size-5 text-primary" />{t.verify.title}</CardTitle>
          <CardDescription>{t.verify.subtitle}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); void byCode(code); }}>
            <Input value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} placeholder="XXXX-XXXX-XXXX-XXXX" dir="ltr"
              className="font-mono tracking-wider" aria-label={t.verify.code} data-testid="verify-code" />
            <Button type="submit" disabled={busy || code.replace(/[^0-9A-F]/gi, "").length < 16}>{busy ? <Loader2 className="size-4 animate-spin" /> : t.verify.check}</Button>
          </form>
          <div>
            <input ref={fileRef} type="file" accept="application/pdf" hidden data-testid="verify-file"
              onChange={(e) => { const f = e.target.files?.[0]; if (f) void run(() => apiUpload<VerifyOut>("/verify/pdf", f)); e.target.value = ""; }} />
            <Button variant="secondary" onClick={() => fileRef.current?.click()} disabled={busy}><FileUp className="size-4" />{t.verify.upload}</Button>
          </div>
          {err && <Alert variant="danger">{err}</Alert>}
          {res && <Result r={res} />}
        </CardContent>
      </Card>
    </main>
  );
}

function Result({ r }: { r: VerifyOut }) {
    const { t, L, date, locale } = useP5();
    if (!r.found) {
      return (
        <Alert variant="danger" title={r.pdf_matches === false ? t.verify.pdfNoMatch : t.verify.notFound} data-testid="verify-notfound">
          {L(r.note)}
        </Alert>
      );
    }
    const ok = !!r.valid_signature;
    return (
      <div className="space-y-3 rounded-2xl border border-border p-4" data-testid="verify-result">
        <p className="flex items-center gap-2 font-semibold">
          {ok ? <CheckCircle2 className="size-5 text-success" /> : <XCircle className="size-5 text-danger" />}{t.verify.found}
          {r.is_demo && <Badge variant="gold">{t.verify.demo}</Badge>}
        </p>
        {r.pdf_matches && <Alert variant="success">{t.verify.pdfMatch}</Alert>}
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
          <dt className="text-muted">{t.verify.sig}</dt><dd><Badge variant={ok ? "success" : "danger"}>{ok ? t.verify.sigOk : t.verify.sigBad}</Badge></dd>
          <dt className="text-muted">{t.common.code}</dt><dd className="font-mono">{r.code}</dd>
          <dt className="text-muted">{locale === "ar" ? "النوع" : "Type"}</dt><dd>{t.verify.kind[r.kind ?? ""] ?? r.kind}</dd>
          <dt className="text-muted">{t.verify.issued}</dt><dd>{date(r.issued_at, true)}</dd>
          <dt className="text-muted">{t.verify.period}</dt><dd className="tabular">{r.period?.from} → {r.period?.to}</dd>
          <dt className="text-muted">{t.verify.sections}</dt><dd>{(r.sections ?? []).map((s) => t.sections[s] ?? s).join("، ")}</dd>
          {r.share_status && <><dt className="text-muted">{t.verify.shareStatus}</dt><dd><Badge variant={r.share_status === "active" ? "success" : "danger"}>{t.share.status[r.share_status]}</Badge></dd></>}
        </dl>
        <p className="rounded-xl bg-warning-bg px-3 py-2 text-xs text-warning">{t.common.notAudited}. {L(r.note)}</p>
      </div>
    );
}
