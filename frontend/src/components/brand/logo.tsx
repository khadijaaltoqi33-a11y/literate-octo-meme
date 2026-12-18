import { cn } from "@/lib/utils";

/** Logos are artwork on a light background: they always sit on a cream tile so they stay legible in dark mode. */
export const LOGO_TILE = "bg-[#FBFAF6] ring-1 ring-black/5";

/** The DAFTER robot (Omani kumma) cropped to its head: the compact mark for headers and loading states. */
export function LogoMark({ className, title = "دَفْتَر AI" }: { className?: string; title?: string }) {
  return (
    <span className={cn("inline-grid size-9 shrink-0 place-items-center overflow-hidden rounded-[28%]", LOGO_TILE, className)}>
      {/* eslint-disable-next-line @next/next/no-img-element -- static brand asset, already sized */}
      <img src="/brand/dafter-mark.webp" alt={title} width={256} height={256} className="size-[92%] object-contain" decoding="async" />
    </span>
  );
}

/** The full logo (robot holding the دفتر book, wordmark and tagline) for hero areas. */
export function LogoFull({ className, priority = false }: { className?: string; priority?: boolean }) {
  return (
    <span className={cn("inline-block overflow-hidden rounded-[2rem] p-3", LOGO_TILE, className)}>
      {/* eslint-disable-next-line @next/next/no-img-element -- static brand asset */}
      <img src="/brand/dafter-logo.webp" width={640} height={638} className="h-auto w-full" decoding="async"
        fetchPriority={priority ? "high" : "auto"} alt="دَفْتَر — مساعدك الذكي لإدارة مشروعك" />
    </span>
  );
}

export function Logo({ className, markClassName, inverted = false }: { className?: string; markClassName?: string; inverted?: boolean }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)} dir="rtl">
      <LogoMark className={markClassName} />
      <span className={cn("font-display text-xl font-bold leading-none", inverted ? "text-white" : "text-brand")}>
        دَفْتَر
      </span>
      <span className={cn("rounded-md border px-1.5 font-display text-xs font-semibold leading-5",
        inverted ? "border-[#d9be8a]/80 text-[#d9be8a]" : "border-accent text-accent-ink")}>AI</span>
    </span>
  );
}
