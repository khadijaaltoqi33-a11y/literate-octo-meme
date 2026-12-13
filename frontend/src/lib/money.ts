// Display helpers only. Amounts arrive from the API as integer baisa or 3-decimal strings; no float math here.
export type Locale = "ar" | "en";

export function formatBaisa(baisa: number, locale: Locale = "ar"): string {
  if (!Number.isSafeInteger(baisa)) throw new Error("baisa must be a safe integer");
  const neg = baisa < 0;
  const abs = Math.abs(baisa);
  const omr = Math.trunc(abs / 1000);
  const frac = String(abs % 1000).padStart(3, "0");
  const grouped = omr.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  // In Arabic, a left-to-right mark keeps the minus sign attached to the left of the digits under RTL layout
  // (otherwise the bidi algorithm renders "-622.750" as "622.750-").
  const num = `${neg ? (locale === "ar" ? "\u200E-" : "-") : ""}${grouped}.${frac}`;
  return locale === "ar" ? `${num} ر.ع` : `OMR ${num}`;
}

/** Validates user input like "12.5" / "١٢٫٥" (max 3 decimals). Returns normalized string or null. */
export function normalizeOmrInput(raw: string): string | null {
  const s = raw.trim().replace(/[٠-٩]/g, (d) => String("٠١٢٣٤٥٦٧٨٩".indexOf(d))).replace("٫", ".").replace(/,/g, "");
  return /^\d{1,9}(\.\d{1,3})?$/.test(s) ? s : null;
}
