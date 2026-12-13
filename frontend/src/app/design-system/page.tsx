"use client";
import Link from "next/link";
import { useState } from "react";
import { Mic, Plus, Send } from "lucide-react";
import { Logo, LogoMark } from "@/components/brand/logo";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Field, PasswordInput } from "@/components/ui/field";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Alert } from "@/components/ui/alert";
import { Chip, Skeleton } from "@/components/ui/misc";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { PreferenceToggles } from "@/components/layout/preference-toggles";
import { StatusBadge } from "@/components/dashboard/status";
import { Money } from "@/components/ui/money";
import { useI18n } from "@/lib/i18n";

const SWATCHES = [
  ["Deep Emerald", "#124C40", "زمردي عميق"], ["Primary Green", "#168568", "أخضر أساسي"], ["Soft Mint", "#E8F5EF", "نعناعي ناعم"],
  ["Warm Ivory", "#F8F7F2", "عاجي دافئ"], ["Muted Gold", "#C7A66B", "ذهبي هادئ"], ["Dark Charcoal", "#182522", "فحمي داكن"],
];

/** Living reference of the DAFTER AI design system (all components are the real ones used in the app). */
export default function DesignSystem() {
  const { locale } = useI18n();
  const [chip, setChip] = useState("cash");
  const ar = locale === "ar";
  return (
    <div className="mx-auto max-w-6xl space-y-10 px-5 py-8">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <Link href="/"><Logo /></Link>
        <PreferenceToggles />
      </header>
      <div>
        <h1 className="text-3xl font-bold text-brand">{ar ? "نظام التصميم" : "Design system"}</h1>
        <p className="mt-1 text-muted">{ar ? "مكونات حقيقية مستخدمة في التطبيق — عربي RTL أولاً، مع دعم الإنجليزية والوضع الداكن." : "Real components used in the app — Arabic RTL first, with English and dark mode."}</p>
      </div>

      <Section title={ar ? "الألوان" : "Colors"}>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {SWATCHES.map(([en, hex, arName]) => (
            <div key={hex} className="overflow-hidden rounded-xl border border-border bg-card">
              <div className="h-16" style={{ background: hex }} />
              <div className="p-2.5 text-sm"><p className="font-medium">{ar ? arName : en}</p><p className="text-xs text-muted" dir="ltr" style={{ textAlign: "start" }}>{hex}</p></div>
            </div>
          ))}
        </div>
      </Section>

      <Section title={ar ? "الخطوط والأرقام" : "Typography & numbers"}>
        <Card><CardContent className="space-y-2 pt-5">
          <p className="font-display text-4xl font-bold text-brand">Alexandria — {ar ? "عناوين" : "Headings"}</p>
          <p className="font-display text-xl font-semibold">{ar ? "مبيعات هذا الشهر" : "This month's sales"}</p>
          <p>IBM Plex Sans Arabic — {ar ? "نص الفقرات والجداول والنماذج بقراءة مريحة." : "Body text, tables and forms with comfortable reading."}</p>
          <p className="font-display text-3xl font-semibold text-primary"><Money baisa={1284750} /></p>
        </CardContent></Card>
      </Section>

      <Section title={ar ? "الأزرار" : "Buttons"}>
        <div className="flex flex-wrap items-center gap-2">
          <Button>{ar ? "أساسي" : "Primary"}</Button>
          <Button variant="secondary">{ar ? "ثانوي" : "Secondary"}</Button>
          <Button variant="soft"><Plus />{ar ? "ناعم" : "Soft"}</Button>
          <Button variant="gold">{ar ? "ذهبي" : "Gold"}</Button>
          <Button variant="ghost">{ar ? "شفاف" : "Ghost"}</Button>
          <Button variant="danger">{ar ? "خطر" : "Danger"}</Button>
          <Button loading>{ar ? "جاري الحفظ" : "Saving"}</Button>
          <Button disabled>{ar ? "معطّل" : "Disabled"}</Button>
          <Button size="icon" aria-label="mic"><Mic /></Button>
          <Button size="sm" variant="link">{ar ? "رابط" : "Link"}</Button>
        </div>
      </Section>

      <div className="grid gap-6 lg:grid-cols-2">
        <Section title={ar ? "الحقول" : "Inputs"}>
          <Card><CardContent className="space-y-4 pt-5">
            <Field id="ds-name" label={ar ? "اسم المشروع" : "Business name"} hint={ar ? "يظهر في تقاريرك" : "Shown on your reports"}>
              <Input id="ds-name" placeholder={ar ? "حلويات أم سالم" : "Um Salem Sweets"} />
            </Field>
            <Field id="ds-amount" label={ar ? "المبلغ (ر.ع)" : "Amount (OMR)"} error={ar ? "مبلغ غير صحيح (حتى 3 خانات عشرية)" : "Invalid amount (up to 3 decimals)"}>
              <Input id="ds-amount" dir="ltr" defaultValue="12.3456" aria-invalid className="text-start" />
            </Field>
            <Field id="ds-pw" label={ar ? "كلمة المرور" : "Password"}>
              <PasswordInput id="ds-pw" defaultValue="Nakhal-2026" showLabel="show" hideLabel="hide" />
            </Field>
            <div className="flex flex-wrap gap-2">
              {["cash", "bank_transfer", "credit"].map((c) => (
                <Chip key={c} selected={chip === c} onClick={() => setChip(c)}>{{ cash: ar ? "نقدًا" : "Cash", bank_transfer: ar ? "تحويل" : "Transfer", credit: ar ? "آجل" : "Credit" }[c]}</Chip>
              ))}
            </div>
          </CardContent></Card>
        </Section>

        <Section title={ar ? "التنبيهات والشارات" : "Alerts & badges"}>
          <div className="space-y-3">
            <Alert variant="info" title={ar ? "معلومة" : "Info"}>{ar ? "سيتم احتساب الأرقام بالكود، لا بالنموذج اللغوي." : "Numbers are computed by code, not the language model."}</Alert>
            <Alert variant="success">{ar ? "تم حفظ المعاملة." : "Transaction saved."}</Alert>
            <Alert variant="warning" title={ar ? "تنبيه سيولة" : "Cash alert"}>{ar ? "مثال توضيحي للتصميم فقط." : "Design example only."}</Alert>
            <Alert variant="danger">{ar ? "تعذّر الاتصال بالخادم." : "Could not reach the server."}</Alert>
            <div className="flex flex-wrap gap-2">
              <Badge>{ar ? "محايد" : "Neutral"}</Badge><Badge variant="success">{ar ? "نجاح" : "Success"}</Badge>
              <Badge variant="warning">{ar ? "تحذير" : "Warning"}</Badge><Badge variant="danger">{ar ? "خطر" : "Danger"}</Badge>
              <Badge variant="gold">{ar ? "بيانات تجريبية" : "Demo data"}</Badge><Badge variant="brand">{ar ? "علامة" : "Brand"}</Badge>
              <StatusBadge phase={null} /><StatusBadge phase={3} />
            </div>
          </div>
        </Section>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Section title={ar ? "البطاقات والنوافذ" : "Cards & modals"}>
          <Card>
            <CardHeader><CardTitle>{ar ? "بطاقة" : "Card"}</CardTitle><CardDescription>{ar ? "حاوية المحتوى الأساسية." : "Primary content container."}</CardDescription></CardHeader>
            <CardContent className="space-y-3">
              <Skeleton className="h-4 w-2/3" /><Skeleton className="h-4 w-1/2" />
              <Dialog>
                <DialogTrigger asChild><Button variant="secondary">{ar ? "افتح نافذة" : "Open modal"}</Button></DialogTrigger>
                <DialogContent closeLabel={ar ? "إغلاق" : "Close"}>
                  <DialogHeader>
                    <DialogTitle>{ar ? "تأكيد العملية" : "Confirm action"}</DialogTitle>
                    <DialogDescription>{ar ? "هذا مثال لنافذة تأكيد. العمليات الحساسة تتطلب تأكيداً صريحاً." : "Example confirmation modal. Sensitive actions require explicit confirmation."}</DialogDescription>
                  </DialogHeader>
                  <DialogFooter>
                    <DialogClose asChild><Button variant="secondary">{ar ? "إلغاء" : "Cancel"}</Button></DialogClose>
                    <DialogClose asChild><Button>{ar ? "تأكيد" : "Confirm"}</Button></DialogClose>
                  </DialogFooter>
                </DialogContent>
              </Dialog>
            </CardContent>
          </Card>
        </Section>

        <Section title={ar ? "الجداول" : "Tables"}>
          <Table>
            <THead><TR><TH>{ar ? "البند" : "Item"}</TH><TH>{ar ? "النوع" : "Type"}</TH><TH className="text-end">{ar ? "المبلغ" : "Amount"}</TH></TR></THead>
            <TBody>
              {[["غاز", "Gas", 6500], ["إنترنت", "Internet", 15000], ["إيجار", "Rent", 180000]].map(([a, e, b]) => (
                <TR key={a as string}><TD>{ar ? a : e}</TD><TD><Badge variant="neutral">{ar ? "مصروف ثابت" : "Fixed"}</Badge></TD>
                  <TD className="text-end"><Money baisa={b as number} /></TD></TR>
              ))}
            </TBody>
          </Table>
          <p className="mt-2 text-xs text-muted">{ar ? "بيانات توضيحية لعرض المكون فقط." : "Illustrative data for the component only."}</p>
        </Section>
      </div>

      <Section title={ar ? "الشعار" : "Logo"}>
        <div className="flex flex-wrap items-center gap-6">
          <Logo /><LogoMark className="size-16" />
          <div className="rounded-2xl bg-sidebar p-4"><Logo inverted /></div>
          <div className="flex items-center gap-2 rounded-xl border border-border bg-card p-1.5">
            <span className="grid size-9 place-items-center rounded-lg bg-mint text-primary"><Mic className="size-4" /></span>
            <span className="px-2 text-sm text-muted">{ar ? "اكتب أو تكلم مع دفتر…" : "Type or talk to Dafter…"}</span>
            <span className="grid size-9 place-items-center rounded-lg bg-primary text-primary-fg"><Send className="size-4 rtl:-scale-x-100" /></span>
          </div>
        </div>
      </Section>
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return <section className="space-y-3"><h2 className="text-lg font-semibold">{title}</h2>{children}</section>;
}
