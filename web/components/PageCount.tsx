"use client";

import { useState } from "react";

import type { PageCount as Count } from "@/lib/types";

const WIDTH = 168;
const HEIGHT = 44;
const INSET = 5; // room for the dot

const dayLabel = (day: string) => new Date(`${day}T00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });
const pagesLabel = (n: number) => `${n.toLocaleString()} page${n === 1 ? "" : "s"}`;

/** One number of this month and its line, a point per day. Pointing at the line reads a day out under the number. */
export function PageCount({ label, count }: { label: string; count: Count | null }) {
  const [pointed, setPointed] = useState<number | null>(null);
  const days = count?.days ?? [];
  const most = Math.max(1, ...days.map((d) => d.pages));
  const step = days.length > 1 ? (WIDTH - 2 * INSET) / (days.length - 1) : 0;
  const x = (i: number) => (days.length > 1 ? INSET + i * step : WIDTH - INSET);
  const y = (i: number) => HEIGHT - INSET - (days[i].pages / most) * (HEIGHT - 2 * INSET);
  const shown = pointed ?? days.length - 1;
  return (
    <div className="rounded-2xl bg-panel p-4 edged">
      <h3 className="text-sm text-ink-muted">{label}</h3>
      <div className="mt-1 flex items-end justify-between gap-4">
        <p className="text-3xl font-semibold tracking-tight">{count ? count.pages.toLocaleString() : "–"}</p>
        {days.length > 0 && (
          <svg
            role="img"
            aria-label={`Pages per day: ${days.map((d) => `${dayLabel(d.day)} ${d.pages}`).join(", ")}`}
            width={WIDTH}
            height={HEIGHT}
            className="shrink-0 touch-none"
            onPointerMove={(e) => {
              const at = e.clientX - e.currentTarget.getBoundingClientRect().left - INSET;
              setPointed(step ? Math.min(days.length - 1, Math.max(0, Math.round(at / step))) : 0);
            }}
            onPointerLeave={() => setPointed(null)}
          >
            <rect width={WIDTH} height={HEIGHT} fill="transparent" />
            <line x1={INSET} x2={WIDTH - INSET} y1={HEIGHT - INSET} y2={HEIGHT - INSET} className="stroke-edge" />
            {pointed !== null && <line x1={x(shown)} x2={x(shown)} y1={0} y2={HEIGHT} className="stroke-edge-strong" />}
            <polyline points={days.map((_, i) => `${x(i)},${y(i)}`).join(" ")} fill="none" strokeWidth="2" strokeLinecap="round"
              strokeLinejoin="round" className="stroke-ink-muted" />
            <circle cx={x(shown)} cy={y(shown)} r="4" strokeWidth="2" className="fill-ink stroke-panel" />
          </svg>
        )}
      </div>
      <p className="mt-1 text-xs text-ink-muted">
        {pointed === null ? "This month" : `${dayLabel(days[shown].day)}: ${pagesLabel(days[shown].pages)}`}
      </p>
    </div>
  );
}
