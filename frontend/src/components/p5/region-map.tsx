"use client";
// Schematic (not survey-accurate) map of the seven wilayats of North Al Sharqiyah. Relative positions follow the
// real layout (Dema Wa Thaieen north, Wadi Bani Khalid north-east, Al Mudhaibi west, Sinaw south-west, Ibra centre,
// Al Qabil east, Bidiyah south-east) but boundaries are simplified polygons for illustration only.
import * as React from "react";
import type { EconRow } from "@/lib/portals";
import { cn } from "@/lib/utils";

type Shape = { d: string; cx: number; cy: number };
const SHAPES: Record<string, Shape> = {
  dima_wa_attaiyin: { d: "M40 26 L120 10 L214 18 L222 84 L166 98 L118 104 L54 86 Z", cx: 134, cy: 56 },
  wadi_bani_khalid: { d: "M214 18 L300 22 L372 40 L362 112 L300 116 L262 112 L222 84 Z", cx: 296, cy: 70 },
  al_mudhaibi: { d: "M22 96 L54 86 L118 104 L132 140 L150 172 L124 230 L64 222 L28 202 Z", cx: 84, cy: 156 },
  ibra: { d: "M118 104 L166 98 L222 84 L262 112 L244 152 L150 172 L132 140 Z", cx: 190, cy: 130 },
  al_qabil: { d: "M262 112 L300 116 L362 112 L338 150 L304 186 L244 152 Z", cx: 300, cy: 146 },
  sinaw: { d: "M28 202 L64 222 L124 230 L140 292 L84 300 L36 288 Z", cx: 84, cy: 258 },
  bidiyah: { d: "M150 172 L244 152 L304 186 L346 264 L268 296 L140 292 L124 230 Z", cx: 232, cy: 232 },
};

export type MapMetric = "businesses" | "revenue_growth_pct" | "financing_need_baisa";

export function valueOf(r: EconRow | undefined, metric: MapMetric): number | null {
  if (!r || r.suppressed) return null;
  const v = r[metric];
  return v === null || v === undefined ? null : Number(v);
}

/** Sequential (one hue, light→dark) for counts/amounts; diverging (two hues, neutral midpoint) for growth. */
function fillFor(v: number | null, metric: MapMetric, max: number, absMax: number) {
  if (v === null) return "url(#hatch)";
  if (metric === "revenue_growth_pct") {
    const k = absMax ? Math.min(1, Math.abs(v) / absMax) : 0;
    const pct = Math.round(15 + k * 70);
    return `color-mix(in oklab, ${v >= 0 ? "var(--chart-in)" : "var(--chart-out)"} ${pct}%, var(--muted-bg))`;
  }
  const k = max ? v / max : 0;
  return `color-mix(in oklab, var(--chart-in) ${Math.round(14 + k * 76)}%, var(--card))`;
}

export function RegionMap({ rows, metric, selected, onSelect, label, format, hiddenLabel, names }: {
  rows: EconRow[]; metric: MapMetric; selected: string | null; onSelect: (w: string | null) => void; label: string;
  format: (v: number) => string; hiddenLabel: string; names: Record<string, string>;
}) {
  const [hover, setHover] = React.useState<string | null>(null);
  const by = Object.fromEntries(rows.map((r) => [r.wilayat!, r]));
  const vals = Object.keys(SHAPES).map((w) => valueOf(by[w], metric)).filter((v): v is number => v !== null);
  const max = Math.max(0, ...vals), absMax = Math.max(0, ...vals.map(Math.abs));
  return (
    <svg viewBox="0 0 394 316" className="h-auto w-full" direction="ltr" role="group" aria-label={label} data-testid="region-map">
      <defs>
        <pattern id="hatch" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <rect width="7" height="7" fill="var(--muted-bg)" />
          <line x1="0" y1="0" x2="0" y2="7" stroke="var(--border)" strokeWidth="3" />
        </pattern>
      </defs>
      {Object.entries(SHAPES).map(([w, s]) => {
        const v = valueOf(by[w], metric);
        const active = selected === w, hot = hover === w;
        const name = names[w] ?? w;
        const text = v === null ? hiddenLabel : format(v);
        return (
          <g key={w} role="button" tabIndex={0} aria-pressed={active} aria-label={`${name}: ${text}`} data-testid={`map-${w}`}
            className="cursor-pointer outline-none" onMouseEnter={() => setHover(w)} onMouseLeave={() => setHover(null)}
            onFocus={() => setHover(w)} onBlur={() => setHover(null)}
            onClick={() => onSelect(active ? null : w)}
            onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect(active ? null : w); } }}>
            <path d={s.d} fill={fillFor(v, metric, max, absMax)} stroke="var(--card)" strokeWidth={2} strokeLinejoin="round" />
            {(active || hot) && <path d={s.d} fill="none" stroke="var(--brand)" strokeWidth={active ? 3 : 2} strokeLinejoin="round" />}
            <text x={s.cx} y={s.cy - 4} textAnchor="middle" className={cn("fill-foreground text-[11px] font-semibold")} style={{ paintOrder: "stroke", stroke: "var(--card)", strokeWidth: 3 }}>{name}</text>
            <text x={s.cx} y={s.cy + 11} textAnchor="middle" className="fill-muted text-[10px] tabular" style={{ paintOrder: "stroke", stroke: "var(--card)", strokeWidth: 3 }}>{text}</text>
          </g>
        );
      })}
    </svg>
  );
}
