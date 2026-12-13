"use client";
import * as React from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, ArrowRight, HandCoins, Pencil } from "lucide-react";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/misc";
import { Money } from "@/components/ui/money";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { Kpi, TypeBadge, useErrorText } from "@/components/finance/ui";
import { PartyDialog } from "@/components/finance/party-form";
import { api } from "@/lib/api";
import { useBiz, type OpenItem, type Party, type TxnPage } from "@/lib/finance";
import { useF } from "@/messages/finance";

export default function PartyDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { f } = useF();
  const { base } = useBiz();
  const router = useRouter();
  const qc = useQueryClient();
  const errText = useErrorText();
  const [edit, setEdit] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const party = useQuery({ queryKey: ["party", base, id], enabled: !!base, queryFn: () => api<Party>(`${base}/parties/${id}`) });
  const items = useQuery({ queryKey: ["open-items", base, id], enabled: !!base, queryFn: () => api<OpenItem[]>(`${base}/open-items?party_id=${id}`) });
  const txns = useQuery({ queryKey: ["txns", base, "party", id], enabled: !!base, queryFn: () => api<TxnPage>(`${base}/transactions?party_id=${id}&limit=50`) });

  if (party.isError) return <Alert variant="danger">{errText(party.error)}</Alert>;
  const p = party.data;
  if (!p) return <div className="space-y-3"><Skeleton className="h-10 w-64" /><Skeleton className="h-28" /></div>;

  async function archive() {
    setError(null);
    try { await api(`${base}/parties/${id}/archive`, { method: "POST" }); qc.invalidateQueries({ queryKey: ["parties"] }); router.push("/app/parties"); }
    catch (e) { setError(errText(e)); }
  }
  const isCustomer = p.kind !== "supplier";
  const isSupplier = p.kind !== "customer";

  return (
    <div className="space-y-4">
      <Link href="/app/parties" className="inline-flex items-center gap-1 text-sm text-muted hover:text-foreground"><ArrowRight className="size-4 ltr:rotate-180" />{f.party.title}</Link>
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-brand" data-testid="party-name">{p.name}</h1>
          <p className="mt-1 flex flex-wrap items-center gap-2 text-sm text-muted">
            <Badge variant="outline">{f.party.kinds[p.kind]}</Badge>
            {p.phone && <span dir="ltr" className="tabular">{p.phone}</span>}
            {p.archived && <Badge variant="gold">{f.prod.archived}</Badge>}
          </p>
          {p.notes && <p className="mt-2 max-w-prose text-sm">{p.notes}</p>}
        </div>
        <div className="flex flex-wrap gap-2">
          {isCustomer && p.receivable_baisa > 0 && (
            <Link className={buttonVariants()} href={`/app/transactions/new?type=customer_payment&party_id=${p.id}`} data-testid="collect"><HandCoins />{f.party.collect}</Link>
          )}
          {isSupplier && p.payable_baisa > 0 && (
            <Link className={buttonVariants({ variant: isCustomer && p.receivable_baisa > 0 ? "secondary" : "primary" })} href={`/app/transactions/new?type=supplier_payment&party_id=${p.id}`}><HandCoins />{f.party.pay}</Link>
          )}
          <Button variant="secondary" onClick={() => setEdit(true)}><Pencil />{f.common.edit}</Button>
          {!p.archived && <Button variant="ghost" onClick={archive}><Archive />{f.party.archive}</Button>}
        </div>
      </header>
      {error && <Alert variant="danger">{error}</Alert>}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
        <Kpi label={f.party.owesYou} baisa={p.receivable_baisa} testId="party-receivable" />
        <Kpi label={f.party.youOwe} baisa={p.payable_baisa} testId="party-payable" />
        <Kpi label={f.party.openItems} text={String(p.open_items)} />
      </div>

      <Card>
        <CardHeader><CardTitle>{f.party.statement}</CardTitle></CardHeader>
        <CardContent>
          {!items.data ? <Skeleton className="h-16" /> : items.data.length === 0 ? <p className="py-4 text-sm text-muted">{f.dash.noData}</p> : (
            <Table data-testid="open-items">
              <THead><TR><TH>{f.common.no}</TH><TH>{f.common.date}</TH><TH>{f.common.type}</TH><TH>{f.common.total}</TH><TH>{f.common.outstanding}</TH><TH>{f.party.age}</TH></TR></THead>
              <TBody>{items.data.map((o) => (
                <TR key={o.id}>
                  <TD><Link className="tabular text-primary hover:underline" href={`/app/transactions/${o.transaction_id}`}>#{o.transaction_seq}</Link></TD>
                  <TD className="tabular whitespace-nowrap">{o.txn_date}</TD>
                  <TD><TypeBadge type={o.transaction_type} /></TD>
                  <TD><Money baisa={o.original_baisa} /></TD>
                  <TD><Money baisa={o.outstanding_baisa} className="font-semibold" /></TD>
                  <TD className="tabular">{o.age_days} {f.common.days}</TD>
                </TR>
              ))}</TBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle>{f.party.txns}</CardTitle></CardHeader>
        <CardContent>
          {!txns.data ? <Skeleton className="h-16" /> : txns.data.items.length === 0 ? <p className="py-4 text-sm text-muted">{f.tx.empty}</p> : (
            <Table>
              <THead><TR><TH>{f.common.no}</TH><TH>{f.common.date}</TH><TH>{f.common.type}</TH><TH>{f.common.total}</TH><TH>{f.common.paid}</TH><TH>{f.common.status}</TH></TR></THead>
              <TBody>{txns.data.items.map((t) => (
                <TR key={t.id} className={t.status === "voided" ? "opacity-60" : undefined}>
                  <TD><Link className="tabular text-primary hover:underline" href={`/app/transactions/${t.id}`}>#{t.seq}</Link></TD>
                  <TD className="tabular whitespace-nowrap">{t.txn_date}</TD>
                  <TD><TypeBadge type={t.type} /></TD>
                  <TD><Money baisa={t.total_baisa} /></TD>
                  <TD><Money baisa={t.paid_total_baisa} /></TD>
                  <TD>{f.status[t.status]}</TD>
                </TR>
              ))}</TBody>
            </Table>
          )}
        </CardContent>
      </Card>
      <PartyDialog open={edit} onOpenChange={setEdit} party={p} />
    </div>
  );
}
