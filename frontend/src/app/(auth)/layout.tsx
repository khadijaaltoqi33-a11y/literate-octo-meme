"use client";
import Link from "next/link";
import { Logo, LogoFull } from "@/components/brand/logo";
import { PreferenceToggles } from "@/components/layout/preference-toggles";
import { useI18n } from "@/lib/i18n";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  const { m } = useI18n();
  return (
    <div className="grid min-h-dvh lg:grid-cols-[1fr_1.05fr]">
      <div className="flex flex-col px-5 py-5 sm:px-10">
        <header className="flex items-center justify-between">
          <Link href="/"><Logo /></Link>
          <PreferenceToggles />
        </header>
        <main className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center py-10">{children}</main>
      </div>
      <aside className="relative hidden overflow-hidden bg-sidebar lg:block" aria-hidden>
        <div className="absolute inset-0 opacity-[0.07] [background-image:repeating-linear-gradient(0deg,#fff_0,#fff_1px,transparent_1px,transparent_44px)]" />
        <div className="relative flex h-full flex-col justify-center p-14 text-white">
          <LogoFull className="mb-10 w-72 xl:w-80" />
          <p className="font-display text-3xl font-semibold leading-snug">{m.brand.tagline}</p>
          <p className="mt-3 max-w-md text-sidebar-fg">{m.landing.sub}</p>
        </div>
      </aside>
    </div>
  );
}
