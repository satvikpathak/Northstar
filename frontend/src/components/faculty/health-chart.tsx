"use client";

/**
 * Faculty bar chart: how many projects are in each health state. Plain HTML bars on a visible track, so a state with
 * no projects still reads as "0" on an empty track rather than a floating label, and the rows line up at any width.
 */

import * as React from "react";
import { HEALTH_COLORS, healthLabel } from "@/components/health";
import type { Health } from "@/lib/types";

const ORDER: Health[] = ["on_track", "at_risk", "behind", "unknown"];

export function HealthChart({ counts }: { counts: Record<Health, number> }) {
  const data = ORDER.map((h) => ({ key: h, name: healthLabel(h), value: counts[h] ?? 0 }));
  const total = data.reduce((s, d) => s + d.value, 0);
  const max = Math.max(1, ...data.map((d) => d.value));
  return (
    <ul className="grid gap-3" role="img" aria-label={data.map((d) => `${d.name}: ${d.value}`).join(", ")}>
      {data.map((d, i) => (
        <li key={d.key} className="grid grid-cols-[minmax(0,7.5rem)_minmax(0,1fr)_2.5rem] items-center gap-3 text-xs sm:grid-cols-[9rem_minmax(0,1fr)_3.5rem]">
          <span className={d.value ? "truncate text-foreground" : "truncate text-muted-foreground"}>{d.name}</span>
          <span className="relative h-2.5 overflow-hidden rounded-full bg-foreground/[0.06]">
            <span
              className="motion-enter absolute inset-y-0 left-0 origin-left rounded-full"
              style={{ width: `${(d.value / max) * 100}%`, background: HEALTH_COLORS[d.key], "--i": i } as React.CSSProperties}
            />
          </span>
          <span className="text-right tabular-nums">
            <span className={d.value ? "font-semibold" : "text-muted-foreground"}>{d.value}</span>
            {total > 0 && <span className="ml-1 text-muted-foreground max-sm:hidden">{Math.round((d.value / total) * 100)}%</span>}
          </span>
        </li>
      ))}
    </ul>
  );
}
