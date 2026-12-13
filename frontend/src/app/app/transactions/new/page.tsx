"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowRight, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Textarea } from "@/components/ui/input";
import { Field } from "@/components/ui/field";
import { Chip } from "@/components/ui/misc";
import { Money } from "@/components/ui/money";
import { Alert } from "@/components/ui/alert";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, useErrorText } from "@/components/finance/ui";
import { api, ApiError } from "@/lib/api";
import {
  CREDIT_TYPES, DISCOUNT_TYPES, MONEY_TYPES_WITH_ITEMS, PARTY_TYPES, TXN_TYPES, baisaToOmr, lineTotal, newIdempotencyKey,
  omrToBaisa, qtyToMilli, todayMuscat, useBiz, useCategories, useParties, useProducts,
  type Method, type TxnDetail, type TxnPage, type TxnType,
} from "@/lib/finance";
import { useF } from "@/messages/finance";

type Line = { key: string; product_id: string; description: string; quantity: string; unit_price: string };
const emptyLine = (): Line => ({ key: Math.random().toString(36).slice(2), product_id: "", description: "", quantity: "1", unit_price: "" });
const RETURN_OF: Partial<Record<TxnType, TxnType>> = { sale_return: "sale", purchase_return: "purchase" };
const PAYMENTS: TxnType[] = ["customer_payment", "supplier_payment"];

export default function NewTransactionPage() {
  return <React.Suspense><NewTransaction /></React.Suspense>;
}

function NewTransaction() {
  const { f, fmt, locale } = useF();
  const router = useRouter();
  const sp = useSearchParams();
  const qc = useQueryClient();
  const errText = useErrorText();
  const { base, isDemo } = useBiz();
  const correctId = sp.get("correct");
  const products = useProducts();
  const correcting = useQuery({ queryKey: ["txn", base, correctId], enabled: !!base && !!correctId,
    queryFn: () => api<TxnDetail>(`${base}/transactions/${correctId}`) });

  const [type, setType] = React.useState<TxnType>((sp.get("type") as TxnType) ?? "sale");
  const [date, setDate] = React.useState(todayMuscat());
  const [lines, setLines] = React.useState<Line[]>([emptyLine()]);
  const [amount, setAmount] = React.useState("");
  const [discount, setDiscount] = React.useState("");
  const [method, setMethod] = React.useState<Method>("cash");
  const [paid, setPaid] = React.useState("");
  const [partyId, setPartyId] = React.useState(sp.get("party_id") ?? "");
  const [partyName, setPartyName] = React.useState("");
  const [categoryId, setCategoryId] = React.useState("");
  const [transferTo, setTransferTo] = React.useState<Method>("bank_transfer");
  const [relatedId, setRelatedId] = React.useState(sp.get("related_id") ?? "");
  const [restock, setRestock] = React.useState(true);
  const [dueDate, setDueDate] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [reason, setReason] = React.useState("");
  const [review, setReview] = React.useState(false);
  const [dup, setDup] = React.useState<string | null>(null);
  const [saving, setSaving] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [touched, setTouched] = React.useState(false);
  const idemKey = React.useRef(newIdempotencyKey());

  // Prefill when correcting an existing transaction
  const [prefilledFor, setPrefilledFor] = React.useState<string | null>(null);
  const t = correcting.data;
  if (t && prefilledFor !== t.id) {
    setPrefilledFor(t.id);
    setType(t.type); setDate(t.txn_date); setMethod(t.payment_method); setPartyId(t.party_id ?? "");
    setCategoryId(t.category_id ?? ""); setDescription(t.description); setRelatedId(t.related_id ?? "");
    setTransferTo(t.transfer_to ?? "bank_transfer");
    setDiscount(t.discount_baisa ? baisaToOmr(t.discount_baisa) : "");
    setPaid(t.paid_now_baisa !== t.total_baisa && t.payment_method !== "credit" ? baisaToOmr(t.paid_now_baisa) : "");
    if (MONEY_TYPES_WITH_ITEMS.includes(t.type) && t.items.length) {
      setLines(t.items.map((i) => ({ key: i.id, product_id: i.product_id ?? "", description: i.product_id ? "" : i.description,
        quantity: String(Number(i.quantity)), unit_price: baisaToOmr(i.unit_price_baisa) })));
    } else setAmount(baisaToOmr(t.subtotal_baisa));
  }

  const partyKind = PARTY_TYPES[type];
  const parties = useParties(partyKind);
  const cats = useCategories(type === "expense" ? "expense" : type === "other_income" ? "income" : undefined);
  const partyBal = parties.data?.find((p) => p.id === partyId);
  const relatedList = useQuery({
    queryKey: ["related", base, type, partyId], enabled: !!base && !!RETURN_OF[type],
    queryFn: () => api<TxnPage>(`${base}/transactions?type=${RETURN_OF[type]}&status=confirmed&limit=50${partyId ? `&party_id=${partyId}` : ""}`),
  });

  const usesItems = MONEY_TYPES_WITH_ITEMS.includes(type);
  const canCredit = CREDIT_TYPES.includes(type) || !!RETURN_OF[type];
  const canDiscount = DISCOUNT_TYPES.includes(type);
  const productById = new Map((products.data ?? []).map((p) => [p.id, p]));
  const defaultPrice = (pid: string) => {
    const p = productById.get(pid);
    if (!p) return "";
    return baisaToOmr(type === "purchase" || type === "purchase_return" ? p.unit_cost_baisa : p.price_baisa);
  };

  // ---- exact preview (integer baisa); the server recomputes
  const lineCalc = lines.map((l) => {
    const unit = omrToBaisa(l.unit_price || defaultPrice(l.product_id));
    const q = qtyToMilli(l.quantity);
    return { unit, q, total: unit !== null && q !== null ? lineTotal(unit, q) : null };
  });
  const subtotal = usesItems ? lineCalc.reduce((s, l) => s + (l.total ?? 0), 0) : omrToBaisa(amount) ?? 0;
  const disc = canDiscount && discount ? omrToBaisa(discount) ?? 0 : 0;
  const total = subtotal - disc;
  const paidNow = method === "credit" ? 0 : paid ? omrToBaisa(paid) ?? 0 : total;
  const outstanding = Math.max(0, total - paidNow);

  const problems: string[] = [];
  if (usesItems && lineCalc.some((l, i) => l.total === null || (!lines[i].product_id && !lines[i].description.trim())))
    problems.push(f.common.invalidAmount);
  if (!usesItems && omrToBaisa(amount) === null) problems.push(f.common.invalidAmount);
  if (discount && omrToBaisa(discount) === null) problems.push(f.common.invalidAmount);
  if (paid && method !== "credit" && omrToBaisa(paid) === null) problems.push(f.common.invalidAmount);
  if (total <= 0) problems.push(f.common.invalidAmount);
  if (paidNow > total) problems.push(f.common.invalidAmount);
  const needsParty = (CREDIT_TYPES.includes(type) && outstanding > 0) || PAYMENTS.includes(type);
  if (needsParty && !partyId && !partyName.trim()) problems.push(f.common.party);
  if (correctId && reason.trim().length < 3) problems.push(f.form.reason);

  function body(allowDuplicate = false) {
    const b: Record<string, unknown> = {
      type, txn_date: date, payment_method: method, description, idempotency_key: idemKey.current, allow_duplicate: allowDuplicate,
    };
    if (usesItems) b.items = lines.map((l) => ({
      ...(l.product_id ? { product_id: l.product_id } : { description: l.description }), quantity: l.quantity,
      unit_price: l.unit_price || defaultPrice(l.product_id) || undefined,
    }));
    else b.amount = amount;
    if (canDiscount && discount) b.discount = discount;
    if (method !== "credit" && paid && canCredit) b.paid = paid;
    if (partyKind) { if (partyId) b.party_id = partyId; else if (partyName.trim()) b.party_name = partyName.trim(); }
    if (categoryId && (type === "expense" || type === "other_income")) b.category_id = categoryId;
    if (type === "transfer") b.transfer_to = transferTo;
    if (RETURN_OF[type] && relatedId) b.related_id = relatedId;
    if (type === "sale_return") b.restock = restock;
    if (outstanding > 0 && dueDate) b.due_date = dueDate;
    return b;
  }

  async function save(allowDuplicate = false) {
    setSaving(true); setError(null);
    try {
      let id: string; let seq: number;
      if (correctId) {
        const r = await api<TxnDetail>(`${base}/transactions/${correctId}/correct`, { method: "POST", body: { reason, replacement: body() } });
        id = r.id; seq = r.seq;
      } else {
        const r = await api<{ transaction: TxnDetail; replayed: boolean }>(`${base}/transactions`, { method: "POST", body: body(allowDuplicate) });
        id = r.transaction.id; seq = r.transaction.seq;
      }
      ["transactions", "dashboard", "products", "parties", "txn"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
      toast.success(fmt(f.form.savedOk, { n: seq }));
      router.push(`/app/transactions/${id}`);
    } catch (e) {
      setReview(false);
      if (e instanceof ApiError && e.body.code === "possible_duplicate") setDup(e.message_for(locale));
      else setError(errText(e));
      // a failed request did not create anything; keep the same key so a retry stays idempotent
    } finally { setSaving(false); }
  }

  const partyLabel = partyKind === "supplier" ? f.common.supplier : f.common.customer;
  const shownTypes = correctId ? [type] : TXN_TYPES;

  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <Link href={correctId ? `/app/transactions/${correctId}` : "/app/transactions"} className="inline-flex items-center gap-1 text-sm text-muted hover:text-primary">
        <ArrowRight className="size-4 ltr:-scale-x-100" />{f.common.back}
      </Link>
      <h1 className="text-2xl font-bold text-brand">{correctId ? fmt(f.form.correctTitle, { n: correcting.data?.seq ?? "" }) : f.form.newTitle}</h1>
      {correctId && <Alert variant="warning">{f.form.correctNote}</Alert>}
      {isDemo && <Alert variant="info">{f.common.demoBadge}</Alert>}

      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); setTouched(true); if (!problems.length) setReview(true); }} noValidate>
        <Card>
          <CardHeader><CardTitle className="text-base">{f.form.chooseType}</CardTitle></CardHeader>
          <CardContent>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3" role="radiogroup" aria-label={f.form.chooseType} data-testid="type-picker">
              {shownTypes.map((t) => (
                <button key={t} type="button" role="radio" aria-checked={type === t} data-type={t}
                  onClick={() => { setType(t); setRelatedId(""); if (!CREDIT_TYPES.includes(t) && !RETURN_OF[t] && method === "credit") setMethod("cash"); }}
                  className={`rounded-xl border p-3 text-start transition-colors ${type === t ? "border-primary bg-mint/60 ring-1 ring-primary" : "border-border hover:border-primary/50"}`}>
                  <span className="block text-sm font-semibold">{f.types[t]}</span>
                  <span className="block text-xs text-muted">{f.typeHints[t]}</span>
                </button>
              ))}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="grid gap-4 pt-6 sm:grid-cols-2">
            <Field id="txn-date" label={f.common.date}>
              <Input id="txn-date" type="date" value={date} max={todayMuscat()} onChange={(e) => setDate(e.target.value)} required />
            </Field>
            {(type === "expense" || type === "other_income") && (
              <Field id="txn-cat" label={f.common.category}>
                <Select id="txn-cat" value={categoryId} onChange={(e) => setCategoryId(e.target.value)} data-testid="txn-category">
                  <option value="">—</option>
                  {cats.data?.map((c) => <option key={c.id} value={c.id}>{locale === "ar" ? c.name_ar : c.name_en}</option>)}
                </Select>
              </Field>
            )}

            {usesItems ? (
              <div className="space-y-3 sm:col-span-2" data-testid="txn-items">
                <p className="text-sm font-medium">{f.form.items}</p>
                {lines.map((l, i) => {
                  const p = productById.get(l.product_id);
                  return (
                    <div key={l.key} className="grid gap-2 rounded-xl border border-border p-3 sm:grid-cols-[2fr_1fr_1fr_auto]">
                      <div className="space-y-2">
                        <Select aria-label={f.common.product} value={l.product_id} data-testid={`item-product-${i}`}
                          onChange={(e) => setLines((ls) => ls.map((x) => x.key === l.key ? { ...x, product_id: e.target.value, unit_price: "" } : x))}>
                          <option value="">{f.form.customItem}</option>
                          {products.data?.map((pr) => <option key={pr.id} value={pr.id}>{pr.name}</option>)}
                        </Select>
                        {!l.product_id && <Input aria-label={f.form.itemDesc} placeholder={f.form.itemDesc} value={l.description}
                          onChange={(e) => setLines((ls) => ls.map((x) => x.key === l.key ? { ...x, description: e.target.value } : x))} />}
                        {p?.track_inventory && <p className="text-xs text-muted">{fmt(f.form.stock, { n: Number(p.stock_qty) })}</p>}
                      </div>
                      <Input aria-label={f.common.qty} inputMode="decimal" dir="ltr" value={l.quantity} data-testid={`item-qty-${i}`}
                        onChange={(e) => setLines((ls) => ls.map((x) => x.key === l.key ? { ...x, quantity: e.target.value } : x))}
                        aria-invalid={touched && lineCalc[i].q === null} />
                      <Input aria-label={f.common.unitPrice} inputMode="decimal" dir="ltr" placeholder={defaultPrice(l.product_id) || "0.000"} value={l.unit_price}
                        data-testid={`item-price-${i}`} aria-invalid={touched && lineCalc[i].unit === null}
                        onChange={(e) => setLines((ls) => ls.map((x) => x.key === l.key ? { ...x, unit_price: e.target.value } : x))} />
                      <div className="flex items-center justify-between gap-2 sm:flex-col sm:justify-center">
                        <span className="text-sm font-medium">{lineCalc[i].total !== null ? <Money baisa={lineCalc[i].total!} /> : "—"}</span>
                        <Button type="button" variant="ghost" size="icon" aria-label={f.form.removeItem} disabled={lines.length === 1}
                          onClick={() => setLines((ls) => ls.filter((x) => x.key !== l.key))}><Trash2 /></Button>
                      </div>
                    </div>
                  );
                })}
                <Button type="button" variant="secondary" size="sm" onClick={() => setLines((ls) => [...ls, emptyLine()])}><Plus />{f.form.addItem}</Button>
              </div>
            ) : (
              <Field id="txn-amount" label={f.form.amount} error={touched && omrToBaisa(amount) === null ? f.common.invalidAmount : undefined}>
                <Input id="txn-amount" inputMode="decimal" dir="ltr" placeholder="0.000" value={amount} onChange={(e) => setAmount(e.target.value)} data-testid="txn-amount" />
              </Field>
            )}

            {canDiscount && (
              <Field id="txn-discount" label={`${f.common.discount} (${f.common.optional})`}>
                <Input id="txn-discount" inputMode="decimal" dir="ltr" placeholder="0.000" value={discount} onChange={(e) => setDiscount(e.target.value)} data-testid="txn-discount" />
              </Field>
            )}

            <div className="space-y-1.5 sm:col-span-2">
              <p className="text-sm font-medium">{type === "transfer" ? f.common.from : f.common.method}</p>
              <div className="flex flex-wrap gap-2" data-testid="method-picker">
                {(["cash", "bank_transfer", "credit"] as Method[]).filter((m) => m !== "credit" || canCredit).map((m) => (
                  <Chip key={m} selected={method === m} onClick={() => { setMethod(m); if (type === "transfer") setTransferTo(m === "cash" ? "bank_transfer" : "cash"); }} data-method={m}>{f.methods[m]}</Chip>
                ))}
              </div>
              {type === "transfer" && <p className="text-sm text-muted">{f.form.transferTo}: <strong>{f.methods[transferTo]}</strong></p>}
            </div>

            {canCredit && method !== "credit" && (
              <Field id="txn-paid" label={f.form.paidNow} hint={f.form.paidHint}>
                <Input id="txn-paid" inputMode="decimal" dir="ltr" placeholder={baisaToOmr(Math.max(total, 0))} value={paid} onChange={(e) => setPaid(e.target.value)} data-testid="txn-paid" />
              </Field>
            )}

            {partyKind && (
              <div className="space-y-1.5 sm:col-span-2">
                <p className="text-sm font-medium">{partyLabel} {needsParty ? `(${f.common.required})` : `(${f.common.optional})`}</p>
                <div className="grid gap-2 sm:grid-cols-2">
                  <Select aria-label={partyLabel} value={partyId} onChange={(e) => { setPartyId(e.target.value); if (e.target.value) setPartyName(""); }} data-testid="txn-party">
                    <option value="">{f.form.partyPick}</option>
                    {parties.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                  </Select>
                  {!PAYMENTS.includes(type) && (
                    <Input aria-label={f.form.partyNew} placeholder={f.form.partyNew} value={partyName} disabled={!!partyId}
                      onChange={(e) => setPartyName(e.target.value)} data-testid="txn-party-name" />
                  )}
                </div>
                {PAYMENTS.includes(type) && partyBal && (
                  <p className="text-sm text-muted">{f.form.paymentFor}: <Money baisa={type === "customer_payment" ? partyBal.receivable_baisa : partyBal.payable_baisa} className="font-semibold text-foreground" /> · {f.form.allocOldest}</p>
                )}
              </div>
            )}

            {RETURN_OF[type] && (
              <Field id="txn-related" label={f.form.relatedSale} hint={f.form.relatedHint} className="sm:col-span-2">
                <Select id="txn-related" value={relatedId} onChange={(e) => setRelatedId(e.target.value)} data-testid="txn-related">
                  <option value="">—</option>
                  {relatedList.data?.items.map((t) => (
                    <option key={t.id} value={t.id}>#{t.seq} · {t.txn_date} · {t.party_name ?? t.product_name ?? ""} · {baisaToOmr(t.total_baisa)}</option>
                  ))}
                </Select>
              </Field>
            )}
            {type === "sale_return" && (
              <label className="flex items-center gap-2 text-sm sm:col-span-2">
                <input type="checkbox" className="size-4 accent-[var(--primary)]" checked={restock} onChange={(e) => setRestock(e.target.checked)} />{f.form.restock}
              </label>
            )}
            {outstanding > 0 && CREDIT_TYPES.includes(type) && (
              <Field id="txn-due" label={`${f.form.dueDate} (${f.common.optional})`}>
                <Input id="txn-due" type="date" value={dueDate} min={date} onChange={(e) => setDueDate(e.target.value)} />
              </Field>
            )}
            <Field id="txn-desc" label={`${f.common.description} (${f.common.optional})`} className="sm:col-span-2">
              <Textarea id="txn-desc" maxLength={500} value={description} onChange={(e) => setDescription(e.target.value)} className="min-h-16" data-testid="txn-description" />
            </Field>
            {correctId && (
              <Field id="txn-reason" label={f.form.reason} className="sm:col-span-2">
                <Input id="txn-reason" value={reason} onChange={(e) => setReason(e.target.value)} data-testid="txn-reason" />
              </Field>
            )}
          </CardContent>
        </Card>

        <Card className="bg-gradient-to-b from-mint/50 to-card" data-testid="txn-summary">
          <CardContent className="grid gap-2 pt-6 text-sm">
            {usesItems && <Row label={f.common.subtotal} baisa={subtotal} />}
            {disc > 0 && <Row label={f.common.discount} baisa={-disc} />}
            <Row label={f.common.total} baisa={total} strong />
            {canCredit && <Row label={f.common.paid} baisa={paidNow} />}
            {outstanding > 0 && <Row label={f.common.outstanding} baisa={outstanding} warn />}
            <p className="text-xs text-muted">{f.form.previewNote}</p>
          </CardContent>
        </Card>

        {error && <Alert variant="danger" data-testid="txn-error">{error}</Alert>}
        {touched && problems.length > 0 && <Alert variant="warning">{[...new Set(problems)].join(" · ")}</Alert>}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={() => router.back()}>{f.common.cancel}</Button>
          <Button type="submit" data-testid="txn-review">{f.form.review}</Button>
        </div>
      </form>

      <Dialog open={review} onOpenChange={setReview}>
        <DialogContent closeLabel={f.common.close} className="max-h-[90vh] overflow-y-auto">
          <DialogHeader><DialogTitle>{f.form.review}</DialogTitle><DialogDescription>{f.form.reviewSub}</DialogDescription></DialogHeader>
          <dl className="my-4 grid grid-cols-2 gap-x-4 gap-y-2 text-sm" data-testid="review-summary">
            <dt className="text-muted">{f.common.type}</dt><dd className="font-medium">{f.types[type]}</dd>
            <dt className="text-muted">{f.common.date}</dt><dd className="tabular">{date}</dd>
            {usesItems && lines.map((l, i) => (
              <React.Fragment key={l.key}>
                <dt className="text-muted truncate">{productById.get(l.product_id)?.name ?? l.description} × {l.quantity}</dt>
                <dd>{lineCalc[i].total !== null && <Money baisa={lineCalc[i].total!} />}</dd>
              </React.Fragment>
            ))}
            {disc > 0 && <><dt className="text-muted">{f.common.discount}</dt><dd><Money baisa={disc} /></dd></>}
            <dt className="text-muted">{f.common.total}</dt><dd className="font-semibold"><Money baisa={total} /></dd>
            <dt className="text-muted">{f.common.method}</dt><dd>{f.methods[method]}{type === "transfer" ? ` → ${f.methods[transferTo]}` : ""}</dd>
            {canCredit && <><dt className="text-muted">{f.common.paid}</dt><dd><Money baisa={paidNow} /></dd></>}
            {(partyId || partyName) && <><dt className="text-muted">{partyLabel}</dt><dd>{parties.data?.find((p) => p.id === partyId)?.name ?? partyName}</dd></>}
          </dl>
          {outstanding > 0 && (
            <p className="mb-3 flex items-start gap-2 rounded-xl bg-warning-bg p-3 text-sm text-warning">
              <AlertTriangle className="mt-0.5 size-4 shrink-0" />
              {fmt(f.form.outstandingNote, { amount: `${baisaToOmr(outstanding)} ${locale === "ar" ? "ر.ع" : "OMR"}`, who: partyKind === "supplier" ? f.form.whoSupplier : f.form.whoCustomer })}
            </p>
          )}
          <DialogFooter>
            <Button variant="secondary" onClick={() => setReview(false)}>{f.common.edit}</Button>
            <Button onClick={() => save(false)} loading={saving} data-testid="txn-confirm">{f.form.confirmSave}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={!!dup} onOpenChange={(o) => !o && setDup(null)}>
        <DialogContent closeLabel={f.common.close}>
          <DialogHeader><DialogTitle>{f.form.dupTitle}</DialogTitle><DialogDescription>{fmt(f.form.dupBody, { msg: dup ?? "" })}</DialogDescription></DialogHeader>
          <DialogFooter className="mt-4">
            <Button variant="secondary" onClick={() => { setDup(null); router.push("/app/transactions"); }}>{f.common.cancel}</Button>
            <Button onClick={() => { setDup(null); save(true); }} loading={saving} data-testid="dup-confirm">{f.form.dupSave}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function Row({ label, baisa, strong, warn }: { label: string; baisa: number; strong?: boolean; warn?: boolean }) {
  return (
    <div className={`flex items-center justify-between ${strong ? "text-base font-semibold" : ""} ${warn ? "text-warning font-medium" : ""}`}>
      <span>{label}</span><Money baisa={baisa} />
    </div>
  );
}
