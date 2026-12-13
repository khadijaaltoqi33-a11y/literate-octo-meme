"use client";
import Link from "next/link";
import { LogoMark } from "@/components/brand/logo";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/i18n";

export default function NotFound() {
  const { m } = useI18n();
  return (
    <div className="grid min-h-dvh place-items-center px-6 text-center">
      <div>
        <LogoMark className="mx-auto mb-6 size-14" />
        <h1 className="text-2xl font-bold text-brand">{m.notFound.title}</h1>
        <p className="mt-2 text-muted">{m.notFound.body}</p>
        <Button asChild className="mt-6"><Link href="/">{m.notFound.home}</Link></Button>
      </div>
    </div>
  );
}
