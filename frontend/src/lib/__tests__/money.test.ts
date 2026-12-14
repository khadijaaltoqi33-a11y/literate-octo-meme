import { describe, expect, it } from "vitest";
import { formatBaisa, normalizeOmrInput } from "@/lib/money";
import { baisaToOmr, lineTotal, omrToBaisa, qtyToMilli } from "@/lib/finance";

describe("formatBaisa (OMR, 3 decimals, never floats)", () => {
  it("formats Arabic and English with grouping", () => {
    expect(formatBaisa(12500, "ar")).toBe("12.500 ر.ع");
    expect(formatBaisa(1234567890, "en")).toBe("OMR 1,234,567.890");
    expect(formatBaisa(5, "en")).toBe("OMR 0.005");
    expect(formatBaisa(0, "en")).toBe("OMR 0.000");
  });
  it("keeps the minus sign attached under RTL (LRM) and for sub-rial amounts", () => {
    expect(formatBaisa(-622750, "ar")).toBe("‎-622.750 ر.ع");
    expect(formatBaisa(-500, "en")).toBe("OMR -0.500");
  });
  it("refuses non-integer baisa", () => {
    expect(() => formatBaisa(1.5)).toThrow();
    expect(() => formatBaisa(Number.NaN)).toThrow();
  });
});

describe("input parsing mirrors the server rules", () => {
  it("accepts Arabic digits and up to 3 decimals", () => {
    expect(omrToBaisa("١٢٫٥")).toBe(12500);
    expect(omrToBaisa("0.005")).toBe(5);
    expect(omrToBaisa("1,000.250")).toBe(1000250);
    expect(normalizeOmrInput("٣٫٧٥٠")).toBe("3.750");
  });
  it("rejects scientific notation, 4 decimals, negatives and junk", () => {
    for (const bad of ["1e3", "1.0005", "-1", "abc", "", "NaN", "Infinity", "0x10"]) {
      expect(omrToBaisa(bad)).toBeNull();
      expect(normalizeOmrInput(bad)).toBeNull();
    }
  });
  it("quantities: thousandths, positive only", () => {
    expect(qtyToMilli("1.25")).toBe(1250);
    expect(qtyToMilli("٣")).toBe(3000);
    expect(qtyToMilli("0")).toBeNull();
    expect(qtyToMilli("1.0001")).toBeNull();
  });
  it("line totals round half-up to the baisa exactly like the server", () => {
    expect(lineTotal(3335, 1250)).toBe(4169);       // 4.16875 -> 4.169
    expect(lineTotal(4500, 4000)).toBe(18000);
    expect(lineTotal(1, 500)).toBe(1);              // 0.5 baisa -> 1
    expect(lineTotal(999_999_999, 1_000_000)).toBe(999_999_999_000); // no float drift on large values
  });
  it("baisaToOmr keeps the sign of sub-rial negatives", () => {
    expect(baisaToOmr(12500)).toBe("12.500");
    expect(baisaToOmr(-500)).toBe("-0.500");
    expect(baisaToOmr(-1500)).toBe("-1.500");
  });
});
