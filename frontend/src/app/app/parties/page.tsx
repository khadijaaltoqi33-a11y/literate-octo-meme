"use client";
import * as React from "react";
import Link from "next/link";
import { Plus, Search, Users } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Chip, Skeleton } from "@/components/ui/misc";
import { Money } from "@/components/ui/money";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { PartyDialog } from "@/components/finance/party-form";
import { useBiz, useParties } from "@/lib/finance";
import { normalizeSearch } from "@/lib/utils";
import { useF } from "@/messages/finance";

export default function PartiesPage() {
  const { f } = useF();
  const { isDemo } = useBiz();
  const [kind, setKind] = React.useState<"customer" | "supplier" | undefined>(undefined);
  const parties = useParties(kind);
  const [q, setQ] = React.useState("");
  const [open, setOpen] = React.useState(false);
  const list = (parties.data ?? []).filter((p) => !q || normalizeSearch(p.name).includes(normalizeSearch(q)));
  const totals = list.reduce((a, p) => ({ r: a.r + p.receivable_baisa, p: a.p + p.payable_baisa }), { r: 0, p: 0 });

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-brand">{f.party.title}</h1>
          <p className="text-sm text-muted">{f.party.sub} {isDemo && <Badge variant="gold">{f.common.demoBadge}</Badge>}</p>
        </div>
        <Button onClick={() => setOpen(true)} data-testid="add-party"><Plus />{f.party.add}</Button>
      </header>
      <div className="flex flex-wrap items-center gap-2">
        <Chip selected={!kind} onClick={() => setKind(undefined)} className="min-h-9">{f.common.all}</Chip>
        <Chip selected={kind === "customer"} onClick={() => setKind("customer")} className="min-h-9">{f.party.customers}</Chip>
        <Chip selected={kind === "supplier"} onClick={() => setKind("supplier")} className="min-h-9">{f.party.suppliers}</Chip>
        <div className="relative min-w-52 flex-1">
          <Search className="pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2 text-muted" aria-hidden />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={f.common.search} aria-label={f.common.search} className="ps-9" />
        </div>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div className="rounded-2xl border border-border bg-card p-4"><p className="text-xs text-muted">{f.dash.kpi.receivables}</p><Money baisa={totals.r} className="font-display text-xl font-semibold" /></div>
        <div className="rounded-2xl border border-border bg-card p-4"><p className="text-xs text-muted">{f.dash.kpi.payables}</p><Money baisa={totals.p} className="font-display text-xl font-semibold" /></div>
      </div>
      <Card>
        {!parties.data ? <CardContent className="space-y-2 pt-5"><Skeleton className="h-10" /><Skeleton className="h-10" /></CardContent>
          : list.length === 0 ? <CardContent className="flex flex-col items-center gap-2 py-12 text-muted"><Users className="size-8" />{f.party.empty}</CardContent>
          : (
            <Table data-testid="parties-table">
              <THead><TR><TH>{f.party.name}</TH><TH>{f.party.kind}</TH><TH>{f.party.phone}</TH><TH>{f.party.owesYou}</TH><TH>{f.party.youOwe}</TH><TH>{f.party.openItems}</TH></TR></THead>
              <TBody>{list.map((p) => (
                <TR key={p.id}>
                  <TD><Link href={`/app/parties/${p.id}`} className="font-medium text-primary hover:underline">{p.name}</Link></TD>
                  <TD><Badge variant="outline">{f.party.kinds[p.kind]}</Badge></TD>
                  <TD className="tabular" dir="ltr">{p.phone ?? "—"}</TD>
                  <TD>{p.receivable_baisa ? <Money baisa={p.receivable_baisa} className="font-medium text-warning" /> : "—"}</TD>
                  <TD>{p.payable_baisa ? <Money baisa={p.payable_baisa} className="font-medium" /> : "—"}</TD>
                  <TD className="tabular">{p.open_items || "—"}</TD>
                </TR>
              ))}</TBody>
            </Table>
          )}
      </Card>
      <PartyDialog open={open} onOpenChange={setOpen} />
    </div>
  );
}
