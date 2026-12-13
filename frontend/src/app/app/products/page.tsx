"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Archive, Package, Plus, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/misc";
import { Money } from "@/components/ui/money";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { ProductDialog } from "@/components/finance/product-form";
import { normalizeSearch } from "@/lib/utils";
import { useBiz, useProducts, type Product } from "@/lib/finance";
import { useF } from "@/messages/finance";

export default function ProductsPage() {
  return <React.Suspense><Products /></React.Suspense>;
}

function Products() {
  const { f } = useF();
  const { isDemo } = useBiz();
  const sp = useSearchParams();
  const router = useRouter();
  const [archived, setArchived] = React.useState(false);
  const products = useProducts(archived);
  const [q, setQ] = React.useState("");
  const [open, setOpen] = React.useState(sp.get("new") === "1");
  const [editing, setEditing] = React.useState<Product | null>(null);
  const list = (products.data ?? []).filter((p) => !q || normalizeSearch(p.name + " " + (p.category ?? "") + " " + p.aliases.join(" ")).includes(normalizeSearch(q)));

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-brand">{f.prod.title}</h1>
          <p className="text-sm text-muted">{f.prod.sub} {isDemo && <Badge variant="gold">{f.common.demoBadge}</Badge>}</p>
        </div>
        <Button onClick={() => { setEditing(null); setOpen(true); }} data-testid="add-product"><Plus />{f.prod.add}</Button>
      </header>
      <div className="flex flex-wrap items-center gap-3">
        <div className="relative min-w-60 flex-1">
          <Search className="pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2 text-muted" aria-hidden />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={f.common.search} aria-label={f.common.search} className="ps-9" />
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" className="size-4 accent-[var(--primary)]" checked={archived} onChange={(e) => setArchived(e.target.checked)} />{f.prod.showArchived}
        </label>
      </div>
      <Card>
        {!products.data ? (
          <CardContent className="space-y-2 pt-5">{Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-10" />)}</CardContent>
        ) : list.length === 0 ? (
          <CardContent className="flex flex-col items-center gap-2 py-12 text-muted"><Package className="size-8" />{f.prod.empty}</CardContent>
        ) : (
          <Table data-testid="products-table">
            <THead><TR><TH>{f.prod.name}</TH><TH>{f.prod.category}</TH><TH>{f.prod.price}</TH><TH>{f.prod.cost}</TH><TH>{f.prod.margin}</TH><TH>{f.prod.stock}</TH><TH /></TR></THead>
            <TBody>{list.map((p) => (
              <TR key={p.id} className={p.archived ? "opacity-60" : "cursor-pointer hover:bg-mint/30"} onClick={() => router.push(`/app/products/${p.id}`)}>
                <TD><Link href={`/app/products/${p.id}`} className="font-medium text-primary hover:underline" onClick={(e) => e.stopPropagation()}>{p.name}</Link>
                  {p.kind === "service" && <Badge variant="outline" className="ms-1">{f.prod.kinds.service}</Badge>}
                  {p.archived && <Badge variant="neutral" className="ms-1"><Archive />{f.prod.archived}</Badge>}</TD>
                <TD className="text-muted">{p.category ?? "—"}</TD>
                <TD><Money baisa={p.price_baisa} /></TD>
                <TD>{p.unit_cost_baisa ? <Money baisa={p.unit_cost_baisa} /> : <Badge variant="warning">{f.prod.noCost}</Badge>}</TD>
                <TD><Money baisa={p.unit_margin_baisa} className={p.unit_margin_baisa < 0 ? "text-danger" : ""} />{p.unit_margin_pct && <span className="text-xs text-muted"> · <bdi dir="ltr">{p.unit_margin_pct}%</bdi></span>}</TD>
                <TD className="tabular">{p.track_inventory ? Number(p.stock_qty) : "—"}</TD>
                <TD><Button size="sm" variant="ghost" onClick={(e) => { e.stopPropagation(); setEditing(p); setOpen(true); }}>{f.common.edit}</Button></TD>
              </TR>
            ))}</TBody>
          </Table>
        )}
      </Card>
      <ProductDialog open={open} onOpenChange={setOpen} product={editing} />
    </div>
  );
}
