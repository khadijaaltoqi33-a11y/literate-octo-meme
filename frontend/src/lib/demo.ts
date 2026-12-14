"use client";
// Guided judge demonstration (Phase 6): server status, one-click demo sign-in and the tour state machine.
import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type Me } from "@/lib/api";

export type DemoAccount = "umsalem" | "aisha" | "maryam" | "financier" | "analyst";
export type OwnerAccount = "umsalem" | "aisha" | "maryam";
export type DemoProfile = { account: OwnerAccount; business: string; category: string; wilayat: string; products: string };
export type DemoStatus = { enabled: false } | { enabled: true; profiles: DemoProfile[]; institutional: string[] };

export function useDemoStatus() {
  return useQuery({ queryKey: ["demo-status"], queryFn: () => api<DemoStatus>("/demo/status"), staleTime: 5 * 60_000 });
}

/** One-click sign-in to a fictional demo account (server refuses unless DEMO_MODE is on). */
export function demoSignIn(account: DemoAccount) {
  return api<Me>("/demo/start", { method: "POST", body: { account } });
}

// ------------------------------------------------------------------------------------------------ tour steps
export type StepKey = "dashboard" | "record" | "extracted" | "confirm" | "updated" | "ask" | "analysis" | "proactive"
  | "pricing" | "passport" | "economy";
export type DemoEventKind = "preview" | "saved" | "answered" | "passport";
export type Step = { key: StepKey; route: string; as: "owner" | "analyst"; advanceOn?: DemoEventKind };

export const STEPS: Step[] = [
  { key: "dashboard", route: "/app", as: "owner" },
  { key: "record", route: "/app/assistant", as: "owner", advanceOn: "preview" },
  { key: "extracted", route: "/app/assistant", as: "owner" },
  { key: "confirm", route: "/app/assistant", as: "owner", advanceOn: "saved" },
  { key: "updated", route: "/app/assistant", as: "owner" },
  { key: "ask", route: "/app/assistant", as: "owner", advanceOn: "answered" },
  { key: "analysis", route: "/app/assistant", as: "owner" },
  { key: "proactive", route: "/app/insights", as: "owner" },
  { key: "pricing", route: "/app/pricing", as: "owner" },
  { key: "passport", route: "/app/passport", as: "owner", advanceOn: "passport" },
  { key: "economy", route: "/economy", as: "analyst" },
];

/** Sentences the judge can send in each profile's voice (Omani Arabic; parsed by the local rules engine). */
export const PHRASES: Record<OwnerAccount, { record: string; product: string }> = {
  umsalem: { record: "بعت ٤ علب حلوى عمانية بـ ١٨ ريال كاش", product: "كيك زعفران" },
  aisha: { record: "بعت علبتين بخور فاخر بـ ١٥ ريال كاش", product: "بخور فاخر (علبة)" },
  maryam: { record: "بعت ٣ سلة سعف كبيرة بـ ٢٧ ريال تحويل بنكي", product: "سلة سعف كبيرة" },
};
export const ASK_PHRASE = "كيف وضع مشروعي هذا الشهر؟";

// ------------------------------------------------------------------------------------------------ tour state
export type Tour = { active: boolean; step: number; profile: OwnerAccount; done: StepKey[]; collapsed?: boolean };
const KEY = "dafter.demoTour";
const listeners = new Set<() => void>();
let cache: { raw: string | null; value: Tour | null } = { raw: null, value: null };

function read(): Tour | null {
  if (typeof window === "undefined") return null;
  const raw = window.localStorage.getItem(KEY);
  if (raw !== cache.raw) {
    let value: Tour | null = null;
    try { value = raw ? (JSON.parse(raw) as Tour) : null; } catch { value = null; }
    cache = { raw, value };
  }
  return cache.value;
}

export function setTour(next: Tour | null | ((t: Tour | null) => Tour | null)) {
  const value = typeof next === "function" ? next(read()) : next;
  if (value) window.localStorage.setItem(KEY, JSON.stringify(value));
  else window.localStorage.removeItem(KEY);
  listeners.forEach((l) => l());
}

function subscribe(l: () => void) {
  listeners.add(l);
  const onStorage = (e: StorageEvent) => { if (e.key === KEY) l(); };
  window.addEventListener("storage", onStorage);
  return () => { listeners.delete(l); window.removeEventListener("storage", onStorage); };
}

export function useTour(): Tour | null {
  return React.useSyncExternalStore(subscribe, read, () => null);
}

export function startTour(profile: OwnerAccount) {
  setTour({ active: true, step: 0, profile, done: [] });
}

/** Pages report what really happened (a preview was produced, a transaction was saved…); the tour only advances
 *  on these real events — it never pretends a step succeeded. */
export function demoEvent(kind: DemoEventKind) {
  if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent("dafter:demo", { detail: kind }));
}
