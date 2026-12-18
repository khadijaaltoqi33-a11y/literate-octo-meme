"use client";
import * as React from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ImageUp, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { BusinessLogo } from "@/components/business/business-logo";
import { api, ApiError, apiUpload, type Business } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

const ACCEPT = ["image/png", "image/jpeg", "image/webp"];
const MAX_BYTES = 2 * 1024 * 1024;

const TEXT = {
  ar: {
    title: "شعار المشروع", desc: "يظهر في أعلى لوحتك وفي القائمة. PNG أو JPEG أو WebP حتى 2 ميغابايت.",
    note: "يُعاد ترميز الصورة على الخادم (حد أقصى 512 بكسل) وتُحذف بياناتها الوصفية مثل الموقع الجغرافي.",
    upload: "رفع شعار", replace: "تغيير الشعار", remove: "إزالة", saved: "تم حفظ الشعار", removed: "تمت إزالة الشعار",
    badType: "اختر صورة PNG أو JPEG أو WebP", tooBig: "حجم الصورة أكبر من 2 ميغابايت",
    ownerOnly: "صاحب المشروع فقط يمكنه تغيير الشعار",
  },
  en: {
    title: "Business logo", desc: "Shown at the top of your dashboard and in the menu. PNG, JPEG or WebP up to 2 MB.",
    note: "The image is re-encoded on the server (max 512 px) and its metadata, such as location, is removed.",
    upload: "Upload logo", replace: "Change logo", remove: "Remove", saved: "Logo saved", removed: "Logo removed",
    badType: "Choose a PNG, JPEG or WebP image", tooBig: "The image is larger than 2 MB",
    ownerOnly: "Only the business owner can change the logo",
  },
} as const;

export function LogoSettings({ business }: { business: Business }) {
  const { locale } = useI18n();
  const t = TEXT[locale];
  const qc = useQueryClient();
  const input = React.useRef<HTMLInputElement>(null);
  const [busy, setBusy] = React.useState<"upload" | "remove" | null>(null);
  const isOwner = business.my_role === "owner";
  const path = `/businesses/${business.id}/logo`;

  async function refresh() {
    await qc.invalidateQueries({ queryKey: ["business", business.id] });
  }

  async function onFile(file: File) {
    if (!ACCEPT.includes(file.type)) return void toast.error(t.badType);
    if (file.size > MAX_BYTES) return void toast.error(t.tooBig);
    setBusy("upload");
    try {
      await apiUpload(path, file, true, "PUT");
      await refresh();
      toast.success(t.saved);
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message_for(locale) : String(e));
    } finally {
      setBusy(null);
    }
  }

  async function onRemove() {
    setBusy("remove");
    try {
      await api(path, { method: "DELETE" });
      await refresh();
      toast.success(t.removed);
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message_for(locale) : String(e));
    } finally {
      setBusy(null);
    }
  }

  return (
    <Card data-testid="logo-settings">
      <CardHeader>
        <CardTitle>{t.title}</CardTitle>
        <CardDescription>{t.desc}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex items-center gap-4">
          <BusinessLogo businessId={business.id} name={business.name} version={business.logo_version} className="size-24 rounded-2xl text-3xl" />
          <div className="flex flex-wrap gap-2">
            <input ref={input} type="file" accept={ACCEPT.join(",")} className="sr-only" tabIndex={-1} aria-hidden data-testid="logo-input"
              onChange={(e) => { const f = e.target.files?.[0]; if (f) void onFile(f); e.target.value = ""; }} />
            <Button size="sm" onClick={() => input.current?.click()} disabled={!isOwner || !!busy} loading={busy === "upload"} data-testid="logo-upload">
              <ImageUp />{business.logo_version ? t.replace : t.upload}
            </Button>
            {business.logo_version && (
              <Button size="sm" variant="secondary" onClick={onRemove} disabled={!isOwner || !!busy} loading={busy === "remove"} data-testid="logo-remove">
                <Trash2 />{t.remove}
              </Button>
            )}
          </div>
        </div>
        <p className="text-xs text-muted">{isOwner ? t.note : t.ownerOnly}</p>
      </CardContent>
    </Card>
  );
}
