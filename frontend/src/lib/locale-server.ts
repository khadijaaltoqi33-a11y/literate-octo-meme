import "server-only";
import { cookies } from "next/headers";
import type { Locale } from "@/lib/i18n";

export async function getServerLocale(): Promise<Locale> {
  const v = (await cookies()).get("dafter_locale")?.value;
  return v === "en" ? "en" : "ar";
}
