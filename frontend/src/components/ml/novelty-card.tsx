"use client";

/** Scope page card: how close the project is to its saved related work and to other projects (useInsights). */

import { Cpu, ExternalLink, Lightbulb, Users } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Tooltip } from "@/components/ui/tooltip";
import { useInsights, useSeen, type NoveltyBand } from "@/lib/ml";

// The band describes how close the papers saved for this project are to the idea, not novelty against all
// literature: close work that was never retrieved cannot lower it.
const BAND: Record<NoveltyBand, { variant: "success" | "warning" | "danger" | "secondary"; badge: string; text: string }> = {
  High: {
    variant: "success",
    badge: "Low overlap",
    text: "Overall closeness to the saved papers is low. Still check the nearest paper below: one close paper can sit among distant ones.",
  },
  Medium: {
    variant: "warning",
    badge: "Unclear overlap",
    text: "The saved papers are related; the score cannot tell whether they do the same thing. Read the nearest ones.",
  },
  Low: { variant: "danger", badge: "High overlap", text: "Saved papers look like the same task; differentiate or build on them." },
  Unknown: { variant: "secondary", badge: "Not measured", text: "No related work saved yet." },
};

export function NoveltyCard({ projectId }: { projectId: number | string }) {
  // Below the scope document: load only once it scrolls into view.
  const [ref, seen] = useSeen<HTMLDivElement>();
  const q = useInsights(projectId, seen);
  if (!seen || q.isLoading) return <Skeleton ref={ref} className="h-40 rounded-xl" />;
  if (q.isError || !q.data) return null; // the ML layer is optional; never block the scope page
  const { novelty, nearest_works: works, similar_projects: similar, model } = q.data;
  const band = BAND[novelty.band] ?? BAND.Unknown;
  return (
    <Card data-testid="novelty-card">
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          <Lightbulb className="size-4" /> Closeness to the saved related work
          <Badge variant={band.variant}>{band.badge}</Badge>
          {novelty.score != null && (
            <Tooltip
              content={`Closeness ${novelty.closeness} = mean of the best similarity (${novelty.max_similarity}) and the top-${novelty.thresholds.top_k} mean (${novelty.top_k_mean}) to the papers saved for this project. High overlap at >= ${novelty.thresholds.low_at}, low overlap below ${novelty.thresholds.high_below}, unclear in between. ${novelty.calibration ? `Calibrated on ${novelty.calibration.ideas} ideas with real papers: it separates same-task from same-field papers well (see /evals), but` : "It"} only knows the papers that were saved.`}
            >
              <span className="font-mono text-xs text-muted-foreground tabular-nums" tabIndex={0}>
                {novelty.score}/100
              </span>
            </Tooltip>
          )}
        </CardTitle>
        <CardDescription className="flex items-center gap-1.5">
          <Cpu className="size-3.5" /> Computed locally with {model} against {novelty.compared_with} saved paper
          {novelty.compared_with === 1 ? "" : "s"}. {band.text}
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-3">
        {works.length > 0 ? (
          <ol className="grid gap-1.5">
            {works.map((w) => (
              <li key={w.paper_id} className="flex items-start gap-2 text-[13px]">
                <span className="mt-0.5 w-10 shrink-0 font-mono text-xs text-muted-foreground tabular-nums">{w.similarity.toFixed(2)}</span>
                <a href={w.url} target="_blank" rel="noreferrer noopener" className="group inline-flex min-w-0 items-start gap-1 hover:text-primary">
                  <span className="line-clamp-2">
                    {w.title}
                    {w.year ? ` (${w.year})` : ""}
                  </span>
                  <ExternalLink className="mt-0.5 size-3 shrink-0 opacity-50 group-hover:opacity-100" />
                </a>
              </li>
            ))}
          </ol>
        ) : (
          <p className="text-[13px] text-muted-foreground">{novelty.note ?? "No related work saved yet."}</p>
        )}
        <p className="flex items-center gap-1.5 border-t pt-3 text-xs text-muted-foreground">
          <Users className="size-3.5" />
          {similar.count === 0
            ? "No other project in the cohort looks similar."
            : `${similar.count} other project${similar.count === 1 ? "" : "s"} in the cohort look${similar.count === 1 ? "s" : ""} similar (cosine >= ${similar.threshold}).`}
          {similar.projects?.length ? ` ${similar.projects.map((s) => s.title).join(", ")}.` : ""}
        </p>
      </CardContent>
    </Card>
  );
}
