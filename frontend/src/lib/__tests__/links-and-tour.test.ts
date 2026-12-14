import { describe, expect, it } from "vitest";
import { safeLink } from "@/lib/intel";
import { ASK_PHRASE, PHRASES, STEPS } from "@/lib/demo";

describe("safeLink only allows in-app paths from server text", () => {
  it("keeps valid in-app links", () => {
    expect(safeLink("/app/insights")).toBe("/app/insights");
    expect(safeLink("/app/pricing?product=abc-1")).toBe("/app/pricing?product=abc-1");
    expect(safeLink("/app/transactions/123e4567-e89b-12d3-a456-426614174000")).toBe(
      "/app/transactions/123e4567-e89b-12d3-a456-426614174000");
  });
  it("replaces anything else with a safe default", () => {
    for (const bad of ["javascript:alert(1)", "//evil.example", "https://evil.example/app", "/admin", "/app/../admin",
      "/app/x?next=//evil", "/app\\evil", "data:text/html,x", null, undefined, ""]) {
      expect(safeLink(bad as string)).toBe("/app/insights");
    }
  });
});

describe("judge tour", () => {
  it("follows the 11 steps requested for the hackathon, in order", () => {
    expect(STEPS.map((s) => s.key)).toEqual(["dashboard", "record", "extracted", "confirm", "updated", "ask",
      "analysis", "proactive", "pricing", "passport", "economy"]);
  });
  it("advances event-driven steps only on real events", () => {
    const ev = Object.fromEntries(STEPS.filter((s) => s.advanceOn).map((s) => [s.key, s.advanceOn]));
    expect(ev).toEqual({ record: "preview", confirm: "saved", ask: "answered", passport: "passport" });
    expect(STEPS.at(-1)?.as).toBe("analyst");
  });
  it("uses the exact Omani Arabic question and phrases", () => {
    expect(ASK_PHRASE).toBe("كيف وضع مشروعي هذا الشهر؟");
    expect(PHRASES.umsalem.record).toContain("حلوى عمانية");
  });
});
