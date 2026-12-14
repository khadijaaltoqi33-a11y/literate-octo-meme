"use client";
import * as React from "react";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Download, KeyRound, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field, PasswordInput } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { api, apiDownload, ApiError } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

const T = {
  ar: {
    title: "الحساب والخصوصية",
    note: "حقوقك على بياناتك: غيّر كلمة المرور، نزّل نسخة كاملة من بياناتك، أو احذف حسابك.",
    pwTitle: "تغيير كلمة المرور", current: "كلمة المرور الحالية", next: "كلمة المرور الجديدة",
    pwHint: "10 أحرف على الأقل. سيتم تسجيل خروج أجهزتك الأخرى.", pwSave: "تغيير كلمة المرور",
    pwDone: "تم تغيير كلمة المرور وتسجيل خروج الأجهزة الأخرى.",
    exportTitle: "تصدير بياناتي", exportBody: "ملف ZIP يحوي حسابك ومشاريعك ومعاملاتك (CSV) ومنتجاتك وعملاءك وسجل موافقاتك.",
    exportBtn: "تنزيل نسخة من بياناتي", exportDone: "بدأ تنزيل ملف بياناتك.",
    delTitle: "حذف الحساب", delBody: "يُحذف الحساب وكل مشاريعك وسجلاتك المالية نهائياً بعد 7 أيام.",
    delBtn: "حذف حسابي",
    dlgTitle: "تأكيد حذف الحساب",
    dlgItems: ["تنتهي كل جلساتك فوراً.", "تُلغى كل روابط مشاركة الجواز المالي فوراً.",
      "بعد 7 أيام تُحذف مشاريعك ومعاملاتك وقيودك نهائياً.", "تسجيل الدخول خلال الأيام السبعة يلغي الحذف.",
      "ننصحك بتنزيل نسخة من بياناتك أولاً."],
    password: "كلمة المرور", typeDelete: "اكتب DELETE للتأكيد", cancel: "إلغاء", confirm: "احذف حسابي",
    delDone: "سُجّل طلب الحذف. سيُحذف الحساب نهائياً بعد 7 أيام ما لم تسجّل الدخول.",
    showPw: "إظهار كلمة المرور", hidePw: "إخفاء كلمة المرور",
  },
  en: {
    title: "Account & privacy",
    note: "Your rights over your data: change your password, download a full copy, or delete your account.",
    pwTitle: "Change password", current: "Current password", next: "New password",
    pwHint: "At least 10 characters. Your other devices will be signed out.", pwSave: "Change password",
    pwDone: "Password changed; other devices were signed out.",
    exportTitle: "Export my data", exportBody: "A ZIP with your account, businesses, transactions (CSV), products, customers and consent log.",
    exportBtn: "Download a copy of my data", exportDone: "Your data download has started.",
    delTitle: "Delete account", delBody: "Your account, businesses and financial records are permanently deleted after 7 days.",
    delBtn: "Delete my account",
    dlgTitle: "Confirm account deletion",
    dlgItems: ["All your sessions end now.", "All financial passport share links are revoked now.",
      "After 7 days your businesses, transactions and ledger are permanently deleted.",
      "Signing in within the 7 days cancels the deletion.", "We recommend downloading a copy of your data first."],
    password: "Password", typeDelete: "Type DELETE to confirm", cancel: "Cancel", confirm: "Delete my account",
    delDone: "Deletion requested. The account will be permanently deleted after 7 days unless you sign in.",
    showPw: "Show password", hidePw: "Hide password",
  },
};

export function AccountPrivacy() {
  const { locale } = useI18n();
  const t = T[locale];
  const qc = useQueryClient();
  const router = useRouter();
  const err = (e: unknown) => toast.error(e instanceof ApiError ? e.message_for(locale) : String(e));

  const [cur, setCur] = React.useState("");
  const [nxt, setNxt] = React.useState("");
  const [pwBusy, setPwBusy] = React.useState(false);
  async function changePassword(e: React.FormEvent) {
    e.preventDefault();
    setPwBusy(true);
    try {
      await api<void>("/auth/password", { method: "POST", body: { current_password: cur, new_password: nxt } });
      setCur(""); setNxt("");
      toast.success(t.pwDone);
    } catch (x) { err(x); } finally { setPwBusy(false); }
  }

  const [exporting, setExporting] = React.useState(false);
  async function exportData() {
    setExporting(true);
    try { await apiDownload("/auth/me/export", "dafter-export.zip"); toast.success(t.exportDone); }
    catch (x) { err(x); } finally { setExporting(false); }
  }

  const [open, setOpen] = React.useState(false);
  const [pw, setPw] = React.useState("");
  const [word, setWord] = React.useState("");
  const [delBusy, setDelBusy] = React.useState(false);
  const close = () => { setPw(""); setWord(""); setOpen(false); };
  async function del() {
    setDelBusy(true);
    try {
      await api("/auth/me/delete", { method: "POST", body: { password: pw, confirm: word } });
      toast.success(t.delDone, { duration: 10_000 });
      qc.clear();
      router.replace("/login");
    } catch (x) { err(x); } finally { setDelBusy(false); }
  }

  return (
    <Card className="md:col-span-2" data-testid="account-privacy">
      <CardHeader>
        <CardTitle>{t.title}</CardTitle>
        <CardDescription>{t.note}</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-6 lg:grid-cols-3">
        <form onSubmit={changePassword} className="space-y-3" aria-labelledby="pw-title">
          <h3 id="pw-title" className="flex items-center gap-2 font-semibold"><KeyRound className="size-4 text-primary" />{t.pwTitle}</h3>
          <Field id="pw-current" label={t.current}>
            <PasswordInput id="pw-current" autoComplete="current-password" value={cur} onChange={(e) => setCur(e.target.value)}
              required showLabel={t.showPw} hideLabel={t.hidePw} />
          </Field>
          <Field id="pw-new" label={t.next} hint={t.pwHint}>
            <PasswordInput id="pw-new" autoComplete="new-password" value={nxt} onChange={(e) => setNxt(e.target.value)}
              required minLength={10} showLabel={t.showPw} hideLabel={t.hidePw} aria-describedby="pw-new-hint" />
          </Field>
          <Button type="submit" disabled={pwBusy || !cur || nxt.length < 10} data-testid="pw-save">{t.pwSave}</Button>
        </form>
        <div className="space-y-3">
          <h3 className="flex items-center gap-2 font-semibold"><Download className="size-4 text-primary" />{t.exportTitle}</h3>
          <p className="text-sm text-muted">{t.exportBody}</p>
          <Button variant="secondary" onClick={() => void exportData()} disabled={exporting} data-testid="export-data">
            <Download />{t.exportBtn}
          </Button>
        </div>
        <div className="space-y-3">
          <h3 className="flex items-center gap-2 font-semibold text-danger"><Trash2 className="size-4" />{t.delTitle}</h3>
          <p className="text-sm text-muted">{t.delBody}</p>
          <Button variant="danger" onClick={() => setOpen(true)} data-testid="delete-account"><Trash2 />{t.delBtn}</Button>
        </div>
      </CardContent>
      <Dialog open={open} onOpenChange={(o) => { if (delBusy) return; if (o) setOpen(true); else close(); }}>
        <DialogContent closeLabel={t.cancel} data-testid="delete-dialog">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-danger"><Trash2 className="size-5" />{t.dlgTitle}</DialogTitle>
            <DialogDescription>{t.delBody}</DialogDescription>
          </DialogHeader>
          <ul className="list-disc space-y-1 ps-5 text-sm text-muted">{t.dlgItems.map((i) => <li key={i}>{i}</li>)}</ul>
          <Field id="del-pw" label={t.password}>
            <PasswordInput id="del-pw" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)}
              showLabel={t.showPw} hideLabel={t.hidePw} />
          </Field>
          <Field id="del-word" label={t.typeDelete}>
            <Input id="del-word" dir="ltr" value={word} onChange={(e) => setWord(e.target.value)} autoComplete="off" data-testid="delete-word" />
          </Field>
          <DialogFooter>
            <Button variant="secondary" onClick={close} disabled={delBusy}>{t.cancel}</Button>
            <Button variant="danger" onClick={() => void del()} disabled={delBusy || !pw || word !== "DELETE"} data-testid="delete-confirm">
              {t.confirm}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  );
}
