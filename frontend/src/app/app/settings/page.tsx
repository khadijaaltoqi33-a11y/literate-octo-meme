"use client";
import { LogOut, ShieldCheck } from "lucide-react";
import { useTheme } from "next-themes";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { useAuth } from "@/components/auth/auth-provider";
import { useToggleLocale } from "@/components/layout/preference-toggles";
import { useCurrentBusiness } from "@/lib/use-business";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import { AccountPrivacy } from "@/components/account/account-privacy";
import { LogoSettings } from "@/components/business/logo-settings";

export default function SettingsPage() {
  const { m, locale } = useI18n();
  const { user, logout } = useAuth();
  const { data: biz } = useCurrentBusiness();
  const { theme, setTheme } = useTheme();
  const toggleLocale = useToggleLocale();
  if (!user) return null;
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold text-brand">{m.settings.title}</h1>
      <div className="grid gap-6 md:grid-cols-2">
        <Card>
          <CardHeader><CardTitle>{m.settings.account}</CardTitle></CardHeader>
          <CardContent className="space-y-3 text-sm">
            <Row k={m.auth.fullName} v={user.full_name} />
            <Row k={m.auth.email} v={<span dir="ltr">{user.email ?? "—"}</span>} />
            <Row k={m.auth.phone} v={<span dir="ltr">{user.phone ?? "—"}</span>} />
            <Row k={m.settings.business} v={biz ? `${biz.name} · ${m.wilayats[biz.wilayat]}` : "—"} />
            <div className="flex gap-1.5 pt-1"><Badge variant="brand">{m.topbar.role[user.role]}</Badge>{user.is_demo && <Badge variant="gold">{m.common.demoAccount}</Badge>}</div>
          </CardContent>
        </Card>
        {biz && <LogoSettings business={biz} />}
        <Card>
          <CardHeader><CardTitle>{m.settings.appearance}</CardTitle></CardHeader>
          <CardContent className="space-y-5">
            <div>
              <p className="mb-2 text-sm text-muted">{m.common.language}</p>
              <div className="flex gap-2">
                {(["ar", "en"] as const).map((l) => (
                  <Button key={l} variant={locale === l ? "primary" : "secondary"} size="sm" onClick={() => locale !== l && toggleLocale()}>
                    {l === "ar" ? "العربية" : "English"}
                  </Button>
                ))}
              </div>
            </div>
            <div>
              <p className="mb-2 text-sm text-muted">{m.common.theme}</p>
              <div className="flex gap-2">
                {(["light", "dark", "system"] as const).map((th) => (
                  <Button key={th} size="sm" variant={theme === th ? "primary" : "secondary"} onClick={() => setTheme(th)}>{m.common[th]}</Button>
                ))}
              </div>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><ShieldCheck className="size-5 text-primary" />{m.settings.security}</CardTitle>
            <CardDescription>{m.settings.securityNote}</CardDescription>
          </CardHeader>
          <CardContent><Button variant="danger" onClick={() => void logout()}><LogOut />{m.auth.logout}</Button></CardContent>
        </Card>
        {!user.is_demo && <AccountPrivacy />}
      </div>
    </div>
  );
}

function Row({ k, v }: { k: string; v: React.ReactNode }) {
  return <div className={cn("flex justify-between gap-4 border-b border-border pb-2 last:border-0")}><span className="text-muted">{k}</span><span className="font-medium">{v}</span></div>;
}
