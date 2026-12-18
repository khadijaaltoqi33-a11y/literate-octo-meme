"use client";
import * as React from "react";
import { LOGO_TILE } from "@/components/brand/logo";
import { cn } from "@/lib/utils";

/** Two initials from the business name, skipping generic first words (e.g. "حلويات أم سالم" -> "أس"). */
export function businessInitials(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  const meaningful = words.length > 1 ? words.slice(1) : words;
  return meaningful.slice(0, 2).map((w) => Array.from(w)[0] ?? "").join("") || "؟";
}

type Props = { businessId: string; name: string; version?: string | null; className?: string; src?: string };

/** A business logo served by the API (members only) or a static demo file; falls back to initials. */
export function BusinessLogo({ businessId, name, version, className, src }: Props) {
  const url = src ?? (version ? `/api/v1/businesses/${businessId}/logo?v=${version}` : null);
  const [failedUrl, setFailedUrl] = React.useState<string | null>(null);
  const failed = failedUrl !== null && failedUrl === url;   // a new version gets a fresh attempt
  return (
    <span className={cn("inline-grid size-10 shrink-0 place-items-center overflow-hidden rounded-xl", url && !failed ? LOGO_TILE : "bg-mint text-primary", className)}
      data-testid="business-logo">
      {url && !failed ? (
        // eslint-disable-next-line @next/next/no-img-element -- authenticated, re-encoded by the API; next/image cannot proxy it
        <img src={url} alt={name} className="size-full object-contain p-[6%]" decoding="async" onError={() => setFailedUrl(url)} />
      ) : (
        <span aria-label={name} role="img" className="font-display text-[0.9em] font-bold leading-none">{businessInitials(name)}</span>
      )}
    </span>
  );
}
