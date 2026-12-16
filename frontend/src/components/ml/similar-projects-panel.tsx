"use client";

/** Faculty panel: pairs of projects that look alike (useSimilarProjects). */

import Link from "next/link";
import { Copy } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useSimilarProjects } from "@/lib/ml";

const SHOWN = 8;

/** Faculty view: pairs of projects whose descriptions are close enough to suggest overlap or duplication. */
export function SimilarProjectsPanel() {
  const q = useSimilarProjects();
  if (q.isLoading) return <Skeleton className="h-28 rounded-xl" />;
  if (q.isError || !q.data) return null;
  const { pairs, threshold, model, compared, pending } = q.data;
  return (
    <Card data-testid="similar-projects">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Copy className="size-4" /> Similar projects
          <Badge variant={pairs.length ? "warning" : "secondary"}>{pairs.length}</Badge>
        </CardTitle>
        <CardDescription>
          Pairs whose idea and scope have cosine similarity at or above {threshold} ({model}, computed locally). Check for
          overlap or duplication. {compared} project{compared === 1 ? "" : "s"} compared
          {pending > 0 ? `; ${pending} not indexed yet (indexing now, refresh in a moment)` : ""}.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {pairs.length === 0 ? (
          <p className="text-[13px] text-muted-foreground">No two projects are that similar.</p>
        ) : (
          <ul className="grid gap-2">
            {pairs.slice(0, SHOWN).map((pair) => (
              <li key={`${pair.a.id}-${pair.b.id}`} className="grid gap-1 rounded-lg border p-3 text-[13px]">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <span className="font-mono text-xs tabular-nums">{pair.similarity.toFixed(2)}</span>
                  <Link prefetch={false} href={`/projects/${pair.a.id}`} className="font-medium hover:text-primary">
                    {pair.a.title}
                  </Link>
                  <span className="text-muted-foreground">({pair.a.owner ?? "unknown"})</span>
                  <span aria-hidden>~</span>
                  <Link prefetch={false} href={`/projects/${pair.b.id}`} className="font-medium hover:text-primary">
                    {pair.b.title}
                  </Link>
                  <span className="text-muted-foreground">({pair.b.owner ?? "unknown"})</span>
                </div>
                {pair.shared_terms.length > 0 && <p className="text-xs text-muted-foreground">Shared terms: {pair.shared_terms.join(", ")}</p>}
              </li>
            ))}
          </ul>
        )}
        {pairs.length > SHOWN && (
          <p className="mt-2 text-xs text-muted-foreground">
            Showing the {SHOWN} most similar of {pairs.length} pairs.
          </p>
        )}
      </CardContent>
    </Card>
  );
}
