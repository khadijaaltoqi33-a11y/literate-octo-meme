import { cn } from "@/lib/utils";

/** Original DAFTER AI mark: a notebook page bound on the right (Arabic book direction) whose ruled lines
 *  become rising growth bars, with a gold four-point spark for the intelligent assistant. */
export function LogoMark({ className, title = "دَفْتَر AI" }: { className?: string; title?: string }) {
  return (
    <svg viewBox="0 0 64 64" className={cn("size-9 shrink-0", className)} role="img" aria-label={title}>
      <rect width="64" height="64" rx="15" fill="#124C40" />
      <rect x="14" y="13" width="33" height="38" rx="5" fill="#F8F7F2" />
      <rect x="43" y="13" width="7" height="38" rx="3" fill="#168568" />
      <g fill="#124C40">
        <circle cx="46.5" cy="20" r="1.5" /><circle cx="46.5" cy="28" r="1.5" />
        <circle cx="46.5" cy="36" r="1.5" /><circle cx="46.5" cy="44" r="1.5" />
      </g>
      <g fill="#168568">
        <rect x="19" y="37" width="5" height="9" rx="1.6" />
        <rect x="26.5" y="31" width="5" height="15" rx="1.6" />
        <rect x="34" y="24" width="5" height="22" rx="1.6" />
      </g>
      <path d="M22 16.5 L23.3 20.7 L27.5 22 L23.3 23.3 L22 27.5 L20.7 23.3 L16.5 22 L20.7 20.7 Z" fill="#C7A66B" />
    </svg>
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
