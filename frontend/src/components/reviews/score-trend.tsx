"use client";

/** Line chart of review scores over time on the reviews tab. */

import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Review } from "@/lib/types";
import { formatShortDate, parseTimestamp, toISODate } from "@/lib/utils";

export function ScoreTrend({ reviews }: { reviews: Review[] }) {
  const data = [...reviews]
    .filter((r) => r.status === "done")
    .sort((a, b) => a.created_at.localeCompare(b.created_at))
    .map((r) => ({ date: formatShortDate(toISODate(parseTimestamp(r.created_at))), score: Math.round(r.overall_score), verdict: r.verdict }));
  return (
    <div className="h-48 w-full" role="img" aria-label={`Review score trend: ${data.map((d) => `${d.date} ${d.score}`).join(", ")}`}>
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: -18 }}>
          <CartesianGrid vertical={false} stroke="var(--border)" strokeDasharray="3 3" />
          <XAxis dataKey="date" tickLine={false} axisLine={false} tick={{ fill: "var(--muted-foreground)", fontSize: 11 }} />
          <YAxis domain={[0, 100]} ticks={[0, 25, 50, 75, 100]} tickLine={false} axisLine={false} tick={{ fill: "var(--muted-foreground)", fontSize: 11 }} />
          <Tooltip
            cursor={{ stroke: "var(--border)" }}
            contentStyle={{ background: "var(--popover)", border: "1px solid var(--border)", borderRadius: 8, fontSize: 12, color: "var(--popover-foreground)" }}
            formatter={(v) => [`${v} / 100`, "Score"]}
          />
          <Line type="monotone" dataKey="score" stroke="var(--primary)" strokeWidth={2} dot={{ r: 3.5, fill: "var(--primary)", strokeWidth: 0 }} activeDot={{ r: 5 }} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
