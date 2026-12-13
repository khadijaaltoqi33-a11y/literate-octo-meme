"use client";
import * as React from "react";
import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowRight, CheckCircle2, Download, FileUp, XCircle } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useErrorText } from "@/components/finance/ui";
import { api, apiDownload, apiUpload } from "@/lib/api";
import { useBiz } from "@/lib/finance";
import { useF } from "@/messages/finance";

type PreviewRow = { row: number; ok: boolean; errors: string[]; raw: Record<string, string>; transaction: Record<string, unknown> | null };
type Preview = { rows: PreviewRow[]; total_rows: number; valid_rows: number; invalid_rows: number };

export default function ImportPage() {
  const { f, fmt } = useF();
  const { base } = useBiz();
  const qc = useQueryClient();
  const errText = useErrorText();
  const [file, setFile] = React.useState<File | null>(null);
  const [preview, setPreview] = React.useState<Preview | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [result, setResult] = React.useState<{ created: number; skipped_already_imported: number } | null>(null);
  const [error, setError] = React.useState<string | null>(null);

  async function runPreview() {
    if (!file) return;
    setBusy(true); setError(null); setResult(null);
    try { setPreview(await apiUpload<Preview>(`${base}/transactions/import/preview`, file)); }
    catch (e) { setError(errText(e)); } finally { setBusy(false); }
  }
  async function commit() {
    if (!preview) return;
    setBusy(true); setError(null);
    try {
      const r = await api<{ created: number; skipped_already_imported: number }>(`${base}/transactions/import/commit`, {
        method: "POST", body: { confirm: true, transactions: preview.rows.filter((r) => r.ok).map((r) => r.transaction) },
      });
      setResult(r); setPreview(null); setFile(null);
      ["transactions", "dashboard", "parties"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
      toast.success(fmt(f.imp.done, { n: r.created }));
    } catch (e) { setError(errText(e)); } finally { setBusy(false); }
  }

  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <Link href="/app/transactions" className="inline-flex items-center gap-1 text-sm text-muted hover:text-primary"><ArrowRight className="size-4 ltr:-scale-x-100" />{f.tx.title}</Link>
      <h1 className="text-2xl font-bold text-brand">{f.imp.title}</h1>
      <p className="text-sm text-muted">{f.imp.sub}</p>
      <Card>
        <CardHeader><CardDescription>{f.imp.supported}</CardDescription></CardHeader>
        <CardContent className="flex flex-wrap items-center gap-3">
          <Button variant="secondary" onClick={() => apiDownload(`${base}/transactions/import/template`, "dafter-import-template.csv").catch((e) => toast.error(errText(e)))}>
            <Download />{f.imp.template}
          </Button>
          <label className="inline-flex h-11 cursor-pointer items-center gap-2 rounded-xl border border-dashed border-primary/60 px-4 text-sm hover:bg-mint/40">
            <FileUp className="size-4 text-primary" />{file ? file.name : f.imp.choose}
            <input type="file" accept=".csv,text/csv" className="sr-only" data-testid="import-file"
              onChange={(e) => { setFile(e.target.files?.[0] ?? null); setPreview(null); }} />
          </label>
          <Button onClick={runPreview} disabled={!file} loading={busy && !preview} data-testid="import-preview">{f.imp.preview}</Button>
        </CardContent>
      </Card>
      {error && <Alert variant="danger">{error}</Alert>}
      {result && <Alert variant="success" data-testid="import-result">{fmt(f.imp.done, { n: result.created })}{result.skipped_already_imported ? ` · ${fmt(f.imp.skipped, { n: result.skipped_already_imported })}` : ""}</Alert>}
      {preview && (
        <Card>
          <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
            <CardTitle className="text-base">{f.imp.rows}: {preview.total_rows}
              <Badge variant="success" className="ms-2">{preview.valid_rows} {f.imp.valid}</Badge>
              {preview.invalid_rows > 0 && <Badge variant="danger" className="ms-1">{preview.invalid_rows} {f.imp.invalid}</Badge>}
            </CardTitle>
            <Button onClick={commit} disabled={!preview.valid_rows} loading={busy} data-testid="import-commit">{fmt(f.imp.commit, { n: preview.valid_rows })}</Button>
          </CardHeader>
          <CardContent className="max-h-[60vh] overflow-auto">
            <Table>
              <THead><TR><TH>{f.imp.row}</TH><TH /><TH>{f.common.date}</TH><TH>{f.common.type}</TH><TH>{f.common.description}</TH><TH>{f.common.amount}</TH><TH>{f.imp.errors}</TH></TR></THead>
              <TBody>{preview.rows.map((r) => (
                <TR key={r.row} className={r.ok ? "" : "bg-danger-bg/40"}>
                  <TD className="tabular">{r.row}</TD>
                  <TD>{r.ok ? <CheckCircle2 className="size-4 text-success" aria-label={f.imp.ok} /> : <XCircle className="size-4 text-danger" aria-label={f.imp.errors} />}</TD>
                  <TD className="tabular">{r.raw.date}</TD><TD>{r.raw.type}</TD><TD className="max-w-48 truncate">{r.raw.description || r.raw.product}</TD>
                  <TD className="tabular" dir="ltr">{r.raw.amount || (r.raw.unit_price ? `${r.raw.quantity || 1} × ${r.raw.unit_price}` : "")}</TD>
                  <TD className="text-xs text-danger">{r.errors.map((c) => f.imp.codes[c] ?? c).join("، ")}</TD>
                </TR>
              ))}</TBody>
            </Table>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
