"use client";
import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { CheckCircle2, FileSpreadsheet, FileText, ShieldCheck, XCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Chip, Skeleton } from "@/components/ui/misc";
import { Money } from "@/components/ui/money";
import { Kpi, PeriodFilter, periodQuery, usePeriod, useErrorText } from "@/components/finance/ui";
import { api, apiDownload } from "@/lib/api";
import { useBiz, type Dashboard } from "@/lib/finance";
import { useF } from "@/messages/finance";
import { useP5 } from "@/messages/p5";
import { planRequired } from "@/lib/portals";
import { useRouter } from "next/navigation";

type LedgerCheck = {
  debit_baisa: number; credit_baisa: number; balanced: boolean; unbalanced_entries: number;
  receivable_ledger_baisa: number; receivable_open_items_baisa: number; receivables_reconciled: boolean;
};

export default function ReportsPage() {
  const { f, locale } = useF();
  const { base, isDemo } = useBiz();
  const errText = useErrorText();
  const p5 = useP5().t;
  const router = useRouter();
  const [period, setPeriod] = usePeriod("month");
  const [lang, setLang] = React.useState<"ar" | "en">(locale);
  const [busy, setBusy] = React.useState<string | null>(null);
  const [ledger, setLedger] = React.useState<LedgerCheck | null>(null);
  const dash = useQuery({
    queryKey: ["dashboard", base, periodQuery(period)], enabled: !!base,
    queryFn: () => api<Dashboard>(`${base}/dashboard?${periodQuery(period)}`),
  });
  const d = dash.data;
  const range = d ? `date_from=${d.period.from}&date_to=${d.period.to}` : "";

  async function run(key: string, fn: () => Promise<void>) {
    setBusy(key);
    try { await fn(); } catch (e) {
      toast.error(errText(e), planRequired(e) !== null ? { action: { label: p5.upgrade.cta, onClick: () => router.push("/app/subscription") } } : undefined);
    } finally { setBusy(null); }
  }
  const pdf = () => run("pdf", () => apiDownload(`${base}/reports/pdf?${periodQuery(period)}&lang=${lang}`, "dafter-report.pdf"));
  const exp = (format: "csv" | "xlsx") => run(format, () => apiDownload(`${base}/transactions/export?format=${format}&lang=${lang}&${range}`, `transactions.${format}`));
  const check = () => run("ledger", async () => setLedger(await api<LedgerCheck>(`${base}/ledger/check`)));

  return (
    <div className="space-y-4">
      <header>
        <h1 className="text-2xl font-bold text-brand">{f.reports.title}</h1>
        <p className="text-sm text-muted">{f.reports.sub} {isDemo && <Badge variant="gold">{f.common.demoBadge}</Badge>}</p>
      </header>
      <PeriodFilter value={period} onChange={setPeriod} keys={["month", "quarter", "year", "all", "custom"]} />
      {dash.isError && <Alert variant="danger">{errText(dash.error)}</Alert>}
      {!d ? <Skeleton className="h-24" /> : (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4" data-testid="report-summary">
          <Kpi label={f.dash.kpi.total_revenue} baisa={d.pnl.total_revenue} />
          <Kpi label={f.dash.kpi.expenses} baisa={d.pnl.expenses} />
          <Kpi label={f.dash.kpi.net_profit} baisa={d.pnl.net_profit} tone="brand" />
          <Kpi label={f.tx.title} text={String(d.transactions_count)} hint={`${f.common.from} ${d.period.from} ${f.common.to} ${d.period.to}`} />
        </div>
      )}

      <div className="flex items-center gap-2 text-sm">
        <span className="text-muted">{f.reports.lang}:</span>
        <Chip selected={lang === "ar"} onClick={() => setLang("ar")} className="min-h-9">العربية</Chip>
        <Chip selected={lang === "en"} onClick={() => setLang("en")} className="min-h-9">English</Chip>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader><CardTitle className="flex items-center gap-2"><FileText className="size-5 text-primary" />{f.reports.pdf}</CardTitle><CardDescription>{f.reports.pdfSub}</CardDescription></CardHeader>
          <CardContent><Button onClick={pdf} loading={busy === "pdf"} disabled={!base} data-testid="gen-pdf"><FileText />{f.reports.generate}</Button></CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle className="flex items-center gap-2"><FileSpreadsheet className="size-5 text-primary" />{f.reports.exportTitle}</CardTitle><CardDescription>{f.reports.exportSub}</CardDescription></CardHeader>
          <CardContent className="flex gap-2">
            <Button variant="secondary" onClick={() => exp("csv")} loading={busy === "csv"} disabled={!d} data-testid="export-csv">{f.tx.exportCsv}</Button>
            <Button variant="secondary" onClick={() => exp("xlsx")} loading={busy === "xlsx"} disabled={!d} data-testid="export-xlsx">{f.tx.exportXlsx}</Button>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader><CardTitle className="flex items-center gap-2"><ShieldCheck className="size-5 text-primary" />{f.reports.ledger}</CardTitle><CardDescription>{f.reports.ledgerSub}</CardDescription></CardHeader>
        <CardContent className="space-y-3">
          <Button variant="soft" onClick={check} loading={busy === "ledger"} data-testid="ledger-check">{f.reports.check}</Button>
          {ledger && (
            <div className="grid gap-2 text-sm sm:grid-cols-2" data-testid="ledger-result">
              <Row ok={ledger.balanced} label={ledger.balanced ? `${f.reports.ok}: ${f.dash.ledgerOk}` : f.reports.fail} />
              <Row ok={ledger.receivables_reconciled} label={f.reports.arMatch} />
              <p>{f.reports.debit}: <Money baisa={ledger.debit_baisa} className="font-semibold" /></p>
              <p>{f.reports.credit}: <Money baisa={ledger.credit_baisa} className="font-semibold" /></p>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function Row({ ok, label }: { ok: boolean; label: string }) {
  return (
    <p className={ok ? "flex items-center gap-1.5 text-success" : "flex items-center gap-1.5 text-danger"}>
      {ok ? <CheckCircle2 className="size-4" /> : <XCircle className="size-4" />}{label}
    </p>
  );
}
