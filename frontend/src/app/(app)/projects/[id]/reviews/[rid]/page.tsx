"use client";

/** One review report: the overall score, then the verdict for each checklist item with its local prior chip. */

import type * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, CircleCheck, ExternalLink, FileSearch, ListTodo, LoaderCircle, Sparkles } from "lucide-react";
import { HealthBadge } from "@/components/health";
import { Markdown } from "@/components/markdown";
import { useProjectId } from "@/components/project/use-project-id";
import { PriorChip } from "@/components/ml/prior-chip";
import { ItemStatusChip, reviewOutcome } from "@/components/reviews/review-bits";
import type { ChecklistPrior } from "@/lib/ml";
import { ScoreRing, scoreColor } from "@/components/score-ring";
import { EmptyState, ErrorState } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, isApiError } from "@/lib/api";
import { qk, useChecklists } from "@/lib/queries";
import type { ReviewItem } from "@/lib/types";
import { cn, formatDateTime } from "@/lib/utils";

const ORDER: Record<string, number> = { missing: 0, partial: 1, met: 2, na: 3 };

const SEGMENTS = [
  { key: "met", label: "met", cls: "bg-emerald-500" },
  { key: "partial", label: "partial", cls: "bg-amber-500" },
  { key: "missing", label: "missing", cls: "bg-red-500" },
  { key: "na", label: "not assessed", cls: "bg-foreground/15" },
] as const;

/** The checklist at a glance: one bar split by verdict, each part as wide as its share of the items. */
function Breakdown({ counts, total }: { counts: Record<string, number>; total: number }) {
  const parts = SEGMENTS.filter((s) => (counts[s.key] ?? 0) > 0);
  const named = SEGMENTS.filter((s) => s.key !== "na" || (counts.na ?? 0) > 0);
  return (
    <div className="mt-4 grid gap-2">
      {total > 0 && (
      <div className="flex h-2 gap-0.5 overflow-hidden rounded-full" role="img" aria-label={named.map((s) => `${counts[s.key] ?? 0} ${s.label}`).join(", ")}>
        {parts.map((s, i) => (
          <span
            key={s.key}
            className={cn("motion-enter h-full first:rounded-l-full last:rounded-r-full", s.cls)}
            style={{ width: `${((counts[s.key] ?? 0) / total) * 100}%`, "--i": i } as React.CSSProperties}
          />
        ))}
      </div>
      )}
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-muted-foreground" aria-hidden={total > 0}>
        {/* Met, partial and missing are always named, a zero included; "not assessed" only when there is any. */}
        {named.map((s) => (
          <span key={s.key} className="inline-flex items-center gap-1.5 tabular-nums">
            <span className={cn("size-2 rounded-full", s.cls)} />
            {counts[s.key] ?? 0} {s.label}
          </span>
        ))}
      </div>
    </div>
  );
}

function ScoreBar({ score }: { score: number }) {
  const pct = Math.round(Math.max(0, Math.min(1, score)) * 100);
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-16 overflow-hidden rounded-full bg-muted" aria-hidden>
        <div className={cn("h-full rounded-full bg-current", scoreColor(pct))} style={{ width: `${pct}%` }} />
      </div>
      <span className="font-mono text-xs tabular-nums">{pct}%</span>
    </div>
  );
}

function Evidence({ text }: { text: string }) {
  if (!text) return <span className="text-muted-foreground">-</span>;
  return <blockquote className="border-l-2 border-primary/40 pl-2.5 text-[13px] text-muted-foreground italic">{text}</blockquote>;
}

function ItemCard({ item }: { item: ReviewItem }) {
  return (
    <div className="grid gap-2 rounded-lg border p-3">
      <div className="flex items-start justify-between gap-2">
        <p className="text-sm font-medium">{item.title}</p>
        <div className="flex flex-wrap justify-end gap-1">
          <PriorChip prior={(item as ReviewItem & { prior?: ChecklistPrior }).prior} />
          <ItemStatusChip status={item.status} />
        </div>
      </div>
      {item.status !== "na" && <ScoreBar score={item.score} />}
      <Evidence text={item.evidence} />
      {item.feedback && <p className="text-[13px]">{item.feedback}</p>}
    </div>
  );
}

export default function ReviewReportPage() {
  const projectId = useProjectId();
  const { rid } = useParams<{ rid: string }>();
  const review = useQuery({
    queryKey: qk.review(rid),
    queryFn: () => api.reviews.get(rid),
    refetchInterval: (q) => (q.state.data?.status === "running" ? 3000 : false),
  });
  const checklists = useChecklists();
  const back = (
    <Button variant="ghost" size="sm" asChild className="-ml-2 w-fit">
      <Link prefetch={false} href={`/projects/${projectId}/reviews`}>
        <ArrowLeft /> All reviews
      </Link>
    </Button>
  );

  if (review.isLoading) {
    return (
      <div className="grid gap-4">
        {back}
        <Skeleton className="h-40 rounded-xl" />
        <Skeleton className="h-96 rounded-xl" />
      </div>
    );
  }
  if (review.isError || !review.data) {
    return (
      <div className="grid gap-4">
        {back}
        {isApiError(review.error, 404) ? (
          <EmptyState icon={FileSearch} title="Review not found" description="It may have been removed." />
        ) : (
          <ErrorState error={review.error} onRetry={() => review.refetch()} title="Couldn't load this review" />
        )}
      </div>
    );
  }

  const r = review.data;
  const checklist = checklists.data?.find((c) => c.id === r.checklist_id);
  const items = [...r.items].sort((a, b) => (ORDER[a.status] ?? 9) - (ORDER[b.status] ?? 9));
  const outcome = reviewOutcome(r);
  const counts = r.items.reduce<Record<string, number>>((acc, i) => ({ ...acc, [i.status]: (acc[i.status] ?? 0) + 1 }), {});

  if (r.status === "running") {
    return (
      <div className="grid gap-4">
        {back}
        <EmptyState
          icon={LoaderCircle}
          title="The reviewer is still working"
          description="This page refreshes automatically when the review is ready."
          action={
            r.run_id ? (
              <Button variant="outline" asChild>
                <Link prefetch={false} href={`/runs/${r.run_id}`}>Watch the trace</Link>
              </Button>
            ) : undefined
          }
        />
      </div>
    );
  }

  return (
    <div className="grid gap-6">
      {back}
      {r.status === "failed" && (
        <ErrorState
          title="This review failed"
          error="The reviewer stopped before finishing. Open the run trace to see why, or submit again."
          className="py-6"
        />
      )}
      <Card className="overflow-hidden">
        <div className="flex flex-col gap-6 p-5 sm:flex-row sm:items-center sm:p-6">
          <ScoreRing value={outcome.score} size={128} stroke={10} label="Overall" />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant={outcome.variant} className="px-2.5 py-1 text-xs">
                {outcome.label}
              </Badge>
              <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
                Schedule <HealthBadge health={r.schedule_status} />
              </span>
            </div>
            {r.summary && <Markdown className="mt-3 max-w-[75ch] text-[13px] text-muted-foreground">{r.summary}</Markdown>}
            <Breakdown counts={counts} total={r.items.length} />
            <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
              <span>{checklist ? checklist.name : `Checklist #${r.checklist_id}`}</span>
              <span>{formatDateTime(r.created_at)}</span>
              {r.run_id && (
                <Link prefetch={false} href={`/runs/${r.run_id}`} className="inline-flex items-center gap-1 hover:text-foreground">
                  Agent trace <ExternalLink className="size-3" />
                </Link>
              )}
            </div>
          </div>
        </div>
      </Card>

      <div className="grid gap-6 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Sparkles className="size-4 text-emerald-500" /> Strengths
            </CardTitle>
          </CardHeader>
          <CardContent>
            {r.strengths.length ? (
              <ul className="grid gap-2 text-[13px]">
                {r.strengths.map((s, i) => (
                  <li key={i} className="flex gap-2">
                    <CircleCheck className="mt-0.5 size-4 shrink-0 text-emerald-500" />
                    {s}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-[13px] text-muted-foreground">{outcome.noStrengths}</p>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <ListTodo className="size-4 text-primary" /> Next actions
            </CardTitle>
          </CardHeader>
          <CardContent>
            {r.next_actions.length ? (
              <ol className="grid gap-2 text-[13px]">
                {r.next_actions.map((s, i) => (
                  <li key={i} className="flex gap-2.5">
                    <span className="grid size-5 shrink-0 place-items-center rounded border text-[11px] font-medium text-muted-foreground tabular-nums">{i + 1}</span>
                    {s}
                  </li>
                ))}
              </ol>
            ) : (
              <p className="text-[13px] text-muted-foreground">{outcome.noNextActions}</p>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Checklist items</CardTitle>
        </CardHeader>
        <CardContent>
          {items.length === 0 ? (
            <p className="text-[13px] text-muted-foreground">No items were assessed.</p>
          ) : (
            <>
              <div className="grid gap-2 md:hidden">
                {items.map((it) => (
                  <ItemCard key={it.item_id} item={it} />
                ))}
              </div>
              <div className="hidden md:block">
                <Table>
                  <TableHeader>
                    <TableRow className="hover:bg-transparent">
                      <TableHead className="w-44">Item</TableHead>
                      <TableHead className="w-28">Status</TableHead>
                      <TableHead className="w-28">Score</TableHead>
                      <TableHead className="w-[28%]">Evidence</TableHead>
                      <TableHead>Feedback</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {items.map((it) => (
                      <TableRow key={it.item_id} className="align-top">
                        <TableCell className="align-top font-medium">
                          {it.title}
                          <div className="font-mono text-[10px] font-normal text-muted-foreground">{it.item_id}</div>
                        </TableCell>
                        <TableCell className="align-top">
                          <div className="flex flex-col items-start gap-1">
                            <ItemStatusChip status={it.status} />
                            <PriorChip prior={(it as ReviewItem & { prior?: ChecklistPrior }).prior} />
                          </div>
                        </TableCell>
                        <TableCell className="align-top">{it.status === "na" ? <span className="text-muted-foreground">-</span> : <ScoreBar score={it.score} />}</TableCell>
                        <TableCell className="align-top whitespace-normal">
                          <Evidence text={it.evidence} />
                        </TableCell>
                        <TableCell className="align-top text-[13px] leading-relaxed whitespace-normal">{it.feedback}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
