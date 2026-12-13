import * as React from "react";
import { cn } from "@/lib/utils";

export function Skeleton({ className, ...p }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("animate-pulse rounded-lg bg-muted-bg", className)} {...p} />;
}

export function Separator({ className }: { className?: string }) {
  return <div role="separator" className={cn("h-px w-full bg-border", className)} />;
}

export function Avatar({ name, className }: { name: string; className?: string }) {
  const initials = name.replace(/\(.*?\)/g, "").trim().split(/\s+/).slice(0, 2).map((w) => w[0]).join("");
  return (
    <span aria-hidden className={cn("grid size-9 shrink-0 place-items-center rounded-full bg-mint font-display text-sm font-semibold text-brand", className)}>
      {initials || "؟"}
    </span>
  );
}

/** Selectable chip used for single/multi choice answers (onboarding). */
export function Chip({ selected, className, ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { selected?: boolean }) {
  return (
    <button type="button" aria-pressed={selected}
      className={cn(
        "inline-flex min-h-11 items-center gap-2 rounded-full border px-4 text-sm transition-colors",
        selected ? "border-primary bg-primary text-primary-fg" : "border-border bg-card hover:border-primary/60 hover:bg-mint/50",
        className,
      )} {...p} />
  );
}
