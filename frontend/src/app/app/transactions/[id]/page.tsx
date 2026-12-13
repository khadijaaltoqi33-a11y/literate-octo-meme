"use client";
import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Ban, History, Pencil, RotateCcw, Wallet } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Input, Textarea } from "@/components/ui/input";
import { Field } from "@/components/ui/field";
import { Alert } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/misc";
import { Money } from "@/components/ui/money";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, TypeBadge, useErrorText } from "@/components/finance/ui";
import { api } from "@/lib/api";
import { useBiz, useCategories, type TxnDetail } from "@/lib/finance";
import { useF } from "@/messages/finance";

export default function TransactionDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { f, fmt, locale } = useF();
  const { base } = useBiz();
  const qc = useQueryClient();
  const errText = useErrorText();
  const q = useQuery({ queryKey: ["txn", base, id], enabled: !!base, queryFn: () => api<TxnDetail>(`${base}/transactions/${id}`) });
  const t = q.data;
  const cats = useCategories(t?.type === "expense" ? "expense" : t?.type === "other_income" ? "income" : undefined);
  const [voidOpen, setVoidOpen] = React.useState(false);
  const [metaOpen, setMetaOpen] = React.useState(false);
  const [reason, setReason] = React.useState("");
  const [desc, setDesc] = React.useState("");
  const [cat, setCat] = React.useState("");
  const [busy, setBusy] = React.useState(false);

  const refresh = () => ["txn", "transactions", "dashboard", "products", "parties"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));

  async function doVoid() {
    setBusy(true);
    try {
      await api(`${base}/transactions/${id}/void`, { method: "POST", body: { reason } });
      toast.success(f.common.saved); setVoidOpen(false); refresh();
    } catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
  }
  async function saveMeta() {
    setBusy(true);
    try {
      await api(`${base}/transactions/${id}`, { method: "PATCH", body: { description: desc, ...(t?.type === "expense" || t?.type === "other_income" ? { category_id: cat || null } : {}) } });
      toast.success(f.common.saved); setMetaOpen(false); refresh();
    } catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
  }

  if (q.isError) return <Alert variant="danger">{errText(q.error)}</Alert>;
  if (!t) return <div className="space-y-3"><Skeleton className="h-10 w-60" /><Skeleton className="h-48" /></div>;
  const voided = t.status === "voided";
  const payType = t.outstanding_baisa > 0 ? (["sale", "other_income"].includes(t.type) ? "customer_payment" : "supplier_payment") : null;

  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <Link href="/app/transactions" className="inline-flex items-center gap-1 text-sm text-muted hover:text-primary">
        <ArrowRight className="size-4 ltr:-scale-x-100" />{f.tx.title}
      </Link>
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <h1 className="text-2xl font-bold text-brand" data-testid="txn-title">{fmt(f.detail.title, { n: t.seq })}</h1>
          <div className="flex flex-wrap items-center gap-1.5">
            <TypeBadge type={t.type} />
            <Badge variant={voided ? "danger" : "success"} data-testid="txn-status">{f.status[t.status]}</Badge>
            <Badge variant="outline">{f.sources[t.source] ?? t.source}</Badge>
          </div>
        </div>
        {!voided && (
          <div className="flex flex-wrap gap-2">
            {payType && t.party_id && (
              <Button size="sm" asChild><Link href={`/app/transactions/new?type=${payType}&party_id=${t.party_id}`}><Wallet />{f.detail.recordPayment}</Link></Button>
            )}
            <Button size="sm" variant="secondary" onClick={() => { setDesc(t.description); setCat(t.category_id ?? ""); setMetaOpen(true); }} data-testid="edit-meta"><Pencil />{f.detail.editMeta}</Button>
            <Button size="sm" variant="secondary" asChild><Link href={`/app/transactions/new?correct=${t.id}`} data-testid="correct"><RotateCcw />{f.detail.correct}</Link></Button>
            <Button size="sm" variant="danger" onClick={() => { setReason(""); setVoidOpen(true); }} data-testid="void"><Ban />{f.detail.void}</Button>
          </div>
        )}
      </header>

      {voided && <Alert variant="danger">{fmt(f.detail.voidedOn, { reason: t.void_reason ?? "" })}
        {t.superseded_by_id && <> · <Link className="underline" href={`/app/transactions/${t.superseded_by_id}`}>{f.detail.supersededBy}</Link></>}</Alert>}
      {t.supersedes_id && <Alert variant="info"><Link className="underline" href={`/app/transactions/${t.supersedes_id}`}>{f.detail.supersedes}</Link></Alert>}

      <Card>
        <CardContent className="grid gap-x-6 gap-y-3 pt-6 text-sm sm:grid-cols-3" data-testid="txn-facts">
          <Fact label={f.common.date}><span className="tabular">{t.txn_date}</span></Fact>
          <Fact label={f.common.total}><Money baisa={t.total_baisa} className="text-lg font-semibold" /></Fact>
          <Fact label={f.common.method}>{f.methods[t.payment_method]}{t.transfer_to ? ` → ${f.methods[t.transfer_to]}` : ""}</Fact>
          <Fact label={f.common.subtotal}><Money baisa={t.subtotal_baisa} /></Fact>
          <Fact label={f.common.discount}><Money baisa={t.discount_baisa} /></Fact>
          <Fact label={f.common.paid}><Money baisa={t.paid_total_baisa} /></Fact>
          <Fact label={f.common.outstanding}>{t.outstanding_baisa ? <Money baisa={t.outstanding_baisa} className="font-semibold text-warning" /> : "—"}</Fact>
          <Fact label={f.common.party}>{t.party_id ? <Link className="text-primary hover:underline" href={`/app/parties/${t.party_id}`}>{t.party_name}</Link> : "—"}</Fact>
          <Fact label={f.common.category}>{(locale === "ar" ? t.category_name_ar : t.category_name_en) ?? "—"}</Fact>
          <Fact label={f.common.description} className="sm:col-span-2">{t.description || "—"}</Fact>
          <Fact label={f.detail.confirmedAt}><span className="tabular text-xs">{new Date(t.confirmed_at).toLocaleString(locale === "ar" ? "ar-OM-u-nu-latn" : "en-GB")}</span></Fact>
          {t.related_id && <Fact label={f.detail.related}><Link className="text-primary hover:underline" href={`/app/transactions/${t.related_id}`}>{f.common.details}</Link></Fact>}
          {t.due_date && <Fact label={f.form.dueDate}>{t.due_date}</Fact>}
        </CardContent>
      </Card>

      {t.items.length > 0 && (
        <Card>
          <CardHeader><CardTitle className="text-base">{f.detail.items}</CardTitle></CardHeader>
          <CardContent>
            <Table>
              <THead><TR><TH>{f.common.product}</TH><TH>{f.common.qty}</TH><TH>{f.common.unitPrice}</TH><TH>{f.common.total}</TH></TR></THead>
              <TBody>{t.items.map((i) => (
                <TR key={i.id}>
                  <TD>{i.product_id ? <Link className="text-primary hover:underline" href={`/app/products/${i.product_id}`}>{i.product_name}</Link> : i.description}</TD>
                  <TD className="tabular">{Number(i.quantity)}</TD><TD><Money baisa={i.unit_price_baisa} /></TD><TD><Money baisa={i.line_total_baisa} /></TD>
                </TR>
              ))}</TBody>
            </Table>
          </CardContent>
        </Card>
      )}

      {(t.allocations_received.length > 0 || t.allocations_made.length > 0) && (
        <Card>
          <CardHeader><CardTitle className="text-base">{t.allocations_made.length ? f.detail.settles : f.detail.payments}</CardTitle></CardHeader>
          <CardContent>
            <ul className="divide-y divide-border text-sm">
              {[...t.allocations_received, ...t.allocations_made].map((a) => {
                const other = t.allocations_made.includes(a) ? { id: a.open_item_transaction_id, seq: a.open_item_transaction_seq } : { id: a.source_transaction_id, seq: a.source_transaction_seq };
                return (
                  <li key={a.id} className="flex items-center justify-between py-2">
                    <Link className="text-primary hover:underline" href={`/app/transactions/${other.id}`}>#{other.seq}</Link>
                    <span className={a.reversed_at ? "line-through text-muted" : "font-medium"}><Money baisa={a.amount_baisa} /></span>
                    {a.reversed_at && <Badge variant="outline">{f.detail.reversed}</Badge>}
                  </li>
                );
              })}
            </ul>
          </CardContent>
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader><CardTitle className="text-base">{f.detail.journal}</CardTitle></CardHeader>
          <CardContent>
            <Table data-testid="journal">
              <THead><TR><TH>{f.detail.account}</TH><TH>{f.detail.debit}</TH><TH>{f.detail.credit}</TH></TR></THead>
              <TBody>{t.journal.map((j, i) => (
                <TR key={i} className={j.entry_kind === "reversal" ? "bg-danger-bg/40" : ""}>
                  <TD><span className="text-xs text-muted tabular">{j.account_code}</span> {locale === "ar" ? j.account_name_ar : j.account_name_en}
                    {j.entry_kind === "reversal" && <Badge variant="danger" className="ms-1">{f.detail.reversal}</Badge>}</TD>
                  <TD>{j.debit_baisa ? <Money baisa={j.debit_baisa} /> : ""}</TD>
                  <TD>{j.credit_baisa ? <Money baisa={j.credit_baisa} /> : ""}</TD>
                </TR>
              ))}</TBody>
            </Table>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle className="flex items-center gap-2 text-base"><History className="size-4" />{f.detail.history}</CardTitle></CardHeader>
          <CardContent>
            <ol className="space-y-3 border-s border-border ps-4 text-sm" data-testid="history">
              {t.history.map((h, i) => (
                <li key={i}>
                  <p className="font-medium">{f.detail.actions[h.action] ?? h.action}</p>
                  <p className="text-xs text-muted tabular">{new Date(h.occurred_at).toLocaleString(locale === "ar" ? "ar-OM-u-nu-latn" : "en-GB")}</p>
                  {typeof h.meta.reason === "string" && <p className="text-xs text-muted">{h.meta.reason}</p>}
                </li>
              ))}
            </ol>
          </CardContent>
        </Card>
      </div>

      <Dialog open={voidOpen} onOpenChange={setVoidOpen}>
        <DialogContent closeLabel={f.common.close}>
          <DialogHeader><DialogTitle>{f.detail.voidTitle}</DialogTitle><DialogDescription>{f.detail.voidBody}</DialogDescription></DialogHeader>
          <Field id="void-reason" label={f.detail.voidReason} className="my-4">
            <Input id="void-reason" value={reason} onChange={(e) => setReason(e.target.value)} data-testid="void-reason" />
          </Field>
          <DialogFooter>
            <Button variant="secondary" onClick={() => setVoidOpen(false)}>{f.common.cancel}</Button>
            <Button variant="danger" disabled={reason.trim().length < 3} loading={busy} onClick={doVoid} data-testid="void-confirm">{f.detail.void}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={metaOpen} onOpenChange={setMetaOpen}>
        <DialogContent closeLabel={f.common.close}>
          <DialogHeader><DialogTitle>{f.detail.editMeta}</DialogTitle><DialogDescription>{f.detail.metaNote}</DialogDescription></DialogHeader>
          <div className="my-4 space-y-3">
            <Field id="meta-desc" label={f.common.description}><Textarea id="meta-desc" value={desc} maxLength={500} onChange={(e) => setDesc(e.target.value)} /></Field>
            {(t.type === "expense" || t.type === "other_income") && (
              <Field id="meta-cat" label={f.common.category}>
                <Select id="meta-cat" value={cat} onChange={(e) => setCat(e.target.value)}>
                  <option value="">—</option>
                  {cats.data?.map((c) => <option key={c.id} value={c.id}>{locale === "ar" ? c.name_ar : c.name_en}</option>)}
                </Select>
              </Field>
            )}
          </div>
          <DialogFooter>
            <Button variant="secondary" onClick={() => setMetaOpen(false)}>{f.common.cancel}</Button>
            <Button loading={busy} onClick={saveMeta}>{f.common.save}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function Fact({ label, children, className }: { label: string; children: React.ReactNode; className?: string }) {
  return <div className={className}><p className="text-xs text-muted">{label}</p><div className="mt-0.5">{children}</div></div>;
}
