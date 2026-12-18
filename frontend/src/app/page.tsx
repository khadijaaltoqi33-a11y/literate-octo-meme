"use client";
import Link from "next/link";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { BadgeCheck, MessagesSquare, ShieldCheck, Sparkles } from "lucide-react";
import { Logo, LogoFull } from "@/components/brand/logo";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { PreferenceToggles } from "@/components/layout/preference-toggles";
import { homeFor, useAuth } from "@/components/auth/auth-provider";
import { useI18n } from "@/lib/i18n";

export default function Landing() {
  const { m, locale } = useI18n();
  const { user } = useAuth();
  const router = useRouter();
  useEffect(() => { if (user) router.replace(homeFor(user)); }, [user, router]);

  const features = [
    { icon: MessagesSquare, t: m.landing.f1t, d: m.landing.f1d },
    { icon: BadgeCheck, t: m.landing.f2t, d: m.landing.f2d },
    { icon: ShieldCheck, t: m.landing.f3t, d: m.landing.f3d },
  ];
  return (
    <div className="min-h-dvh">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-5 py-5">
        <Logo />
        <div className="flex items-center gap-2">
          <PreferenceToggles />
          <Button asChild variant="ghost" size="sm" className="hidden sm:inline-flex"><Link href="/login">{m.landing.login}</Link></Button>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-5 pb-16 pt-8 md:pt-16">
        <div className="grid items-center gap-10 lg:grid-cols-[1.35fr_1fr]">
        <section className="max-w-3xl animate-fade-up">
          <Badge variant="gold" className="mb-5">{m.landing.phaseNote}</Badge>
          <h1 className="text-3xl font-bold leading-[1.4] text-brand md:text-5xl md:leading-[1.35]">{m.landing.hero}</h1>
          <p className="mt-5 max-w-2xl text-lg text-muted">{m.landing.sub}</p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Button asChild size="lg"><Link href="/register">{m.landing.start}</Link></Button>
            <Button asChild size="lg" variant="secondary"><Link href="/login">{m.landing.login}</Link></Button>
            <Button asChild size="lg" variant="gold" data-testid="landing-demo"><Link href="/demo"><Sparkles />{locale === "ar" ? "تجربة الحكام (عرض توضيحي)" : "Judge demo"}</Link></Button>
          </div>
        </section>
        <div className="mx-auto w-full max-w-[22rem] animate-fade-up [animation-delay:120ms] lg:max-w-md">
          <LogoFull priority className="w-full shadow-[0_24px_60px_-30px_rgb(18_76_64/0.45)]" />
        </div>
        </div>
        <section className="mt-16 grid gap-4 md:grid-cols-3">
          {features.map(({ icon: Icon, t, d }) => (
            <div key={t} className="rounded-2xl border border-border bg-card p-6">
              <span className="mb-4 grid size-11 place-items-center rounded-xl bg-mint text-primary"><Icon className="size-5" /></span>
              <h2 className="text-lg font-semibold">{t}</h2>
              <p className="mt-1 text-muted">{d}</p>
            </div>
          ))}
        </section>
        <p className="mt-12 text-center text-sm text-muted">
          <Link className="underline-offset-4 hover:underline" href="/design-system">{m.landing.designSystem}</Link>
        </p>
      </main>
    </div>
  );
}
