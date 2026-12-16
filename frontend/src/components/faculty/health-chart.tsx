"use client";

/** Faculty bar chart: how many projects are in each health state. */

import { Bar, BarChart, Cell, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { HEALTH_COLORS, healthLabel } from "@/components/health";
import type { Health } from "@/lib/types";

const ORDER: Health[] = ["on_track", "at_risk", "behind", "unknown"];

export function HealthChart({ counts }: { counts: Record<Health, number> }) {
  const data = ORDER.map((h) => ({ key: h, name: healthLabel(h), value: counts[h] ?? 0 }));
  return (
    <div className="h-48 w-full" role="img" aria-label={data.map((d) => `${d.name}: ${d.value}`).join(", ")}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ top: 4, right: 28, bottom: 4, left: 8 }}>
          <XAxis type="number" hide allowDecimals={false} />
          <YAxis type="category" dataKey="name" width={124} tickLine={false} axisLine={false} tick={{ fill: "var(--muted-foreground)", fontSize: 12 }} />
          <Tooltip
            cursor={{ fill: "var(--muted)" }}
            contentStyle={{ background: "var(--popover)", border: "1px solid var(--border)", borderRadius: 8, fontSize: 12, color: "var(--popover-foreground)" }}
            formatter={(v) => [v, "Projects"]}
          />
          <Bar dataKey="value" radius={[0, 4, 4, 0]} barSize={18}>
            {data.map((d) => (
              <Cell key={d.key} fill={HEALTH_COLORS[d.key]} />
            ))}
            <LabelList dataKey="value" position="right" style={{ fill: "var(--foreground)", fontSize: 12 }} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
