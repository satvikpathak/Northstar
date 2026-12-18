"use client";

/** Reviews tab: submit work (SubmitForm), run the reviewer, and list past reviews with a score trend. */

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronRight, ClipboardList, Eye, FileText, GitBranch, ScrollText } from "lucide-react";
import { toast } from "sonner";
import { HealthBadge } from "@/components/health";
import { useProjectId } from "@/components/project/use-project-id";
import { verdictVariant } from "@/components/reviews/review-bits";
import { ScoreTrend } from "@/components/reviews/score-trend";
import { SubmitForm } from "@/components/reviews/submit-form";
import { ScoreRing } from "@/components/score-ring";
import { EmptyState, ErrorState } from "@/components/states";
import { useRunAgent } from "@/components/trace/use-run-agent";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { qk, useProject } from "@/lib/queries";
import type { Review, Submission, SubmissionInput } from "@/lib/types";
import { formatDateTime, timeAgo, titleCase } from "@/lib/utils";
import { startRouteProgress } from "@/lib/route-progress";

const KIND_ICON = { pdf: FileText, github: GitBranch, text: ScrollText, url: GitBranch } as const;

function HistoryRow({ r, sub, projectId }: { r: Review; sub?: Submission; projectId: string }) {
  const Icon = sub ? (KIND_ICON[sub.kind] ?? FileText) : FileText;
  return (
    <li>
      <Link prefetch={false}
        href={`/projects/${projectId}/reviews/${r.id}`}
        className="group flex items-center gap-3 rounded-lg p-2.5 transition-colors outline-none hover:bg-accent/60 focus-visible:ring-2 focus-visible:ring-ring"
      >
        <ScoreRing value={r.status === "done" ? r.overall_score : null} size={44} stroke={5} label="Score" />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            {r.status === "done" ? (
              <Badge variant={verdictVariant(r.overall_score)}>{r.verdict || "Reviewed"}</Badge>
            ) : (
              <Badge variant={r.status === "failed" ? "danger" : "info"}>{titleCase(r.status)}</Badge>
            )}
            {r.status === "done" && <HealthBadge health={r.schedule_status} />}
          </div>
          <p className="mt-1 flex items-center gap-1.5 truncate text-xs text-muted-foreground">
            <Icon className="size-3.5 shrink-0" />
            <span className="truncate">{sub?.title || `Submission #${r.submission_id}`}</span>
            {sub?.stage && sub.stage !== "any" && <span>· {titleCase(sub.stage)}</span>}
            {sub?.index_status === "indexing" && <Badge variant="info">Indexing</Badge>}
            {(sub?.index_status === "failed" || sub?.index_status === "not_indexed") && (
              <Badge variant="warning" title="The review will index it when it runs">
                Not indexed yet
              </Badge>
            )}
          </p>
        </div>
        <span className="hidden shrink-0 text-xs text-muted-foreground sm:block" title={formatDateTime(r.created_at)}>
          {timeAgo(r.created_at)}
        </span>
        <ChevronRight className="size-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5" />
      </Link>
    </li>
  );
}

export default function ReviewsPage() {
  const id = useProjectId();
  const router = useRouter();
  const qc = useQueryClient();
  const project = useProject(id);
  const reviews = useQuery({ queryKey: qk.reviews(id), queryFn: () => api.reviews.list(id) });
  const submissions = useQuery({ queryKey: qk.submissions(id), queryFn: () => api.submissions.list(id) });
  const [uploading, setUploading] = React.useState(false);
  const submittedRef = React.useRef<number | null>(null);
  // The finished review could not be looked up (network or API error): shown, never swallowed.
  const [lookupError, setLookupError] = React.useState<unknown>(null);

  const runner = useRunAgent(id, {
    onDone: async (s) => {
      qc.invalidateQueries({ queryKey: qk.submissions(id) });
      if (s.status !== "done") return;
      if (s.recorded) return; // demo mode: the recorded review is in the drawer; nothing was saved here
      try {
        const list = await qc.fetchQuery({ queryKey: qk.reviews(id), queryFn: () => api.reviews.list(id), staleTime: 0 });
        const runId = s.root?.runId;
        const sid = submittedRef.current;
        const match =
          list.find((r) => runId != null && r.run_id === runId) ??
          [...list].filter((r) => sid != null && r.submission_id === sid).sort((a, b) => b.created_at.localeCompare(a.created_at))[0];
        if (match) {
          startRouteProgress();
          router.push(`/projects/${id}/reviews/${match.id}`);
        }
        else toast.warning("The reviewer finished without saving a report", { description: "Open the trace to see what happened." });
      } catch (err) {
        setLookupError(err);
        toast.error("Could not open the review report", { description: err instanceof Error ? err.message : undefined });
      }
    },
  });

  async function handleSubmit(input: SubmissionInput, checklistId: number | null) {
    setUploading(true);
    setLookupError(null);
    try {
      const sub = await api.submissions.create(id, input);
      submittedRef.current = sub.id;
      qc.invalidateQueries({ queryKey: qk.submissions(id) });
      runner.start("reviewer", `Review "${sub.title || `submission #${sub.id}`}"`, (signal) => api.agents.review(id, sub.id, checklistId, signal));
    } catch (err) {
      toast.error("Could not submit", { description: err instanceof Error ? err.message : undefined });
    } finally {
      setUploading(false);
    }
  }

  const list = reviews.data ?? [];
  const subsById = new Map((submissions.data ?? []).map((s) => [s.id, s]));
  const doneCount = list.filter((r) => r.status === "done").length;

  return (
    <div className="grid gap-6 lg:grid-cols-5">
      <Card className="lg:col-span-2 lg:self-start">
        <CardHeader>
          <CardTitle>Submit progress</CardTitle>
          <CardDescription>The Progress Reviewer checks every checklist item and quotes its evidence.</CardDescription>
        </CardHeader>
        <CardContent>
          {project.isLoading ? (
            // Same shape and height as the form (source tabs, upload box, four fields, button): no jump when it loads.
            <div className="grid gap-3" aria-busy>
              <Skeleton className="h-9" />
              <Skeleton className="h-28" />
              {Array.from({ length: 4 }).map((_, i) => (
                <Skeleton key={i} className="h-[62px]" />
              ))}
              <Skeleton className="h-9" />
            </div>
          ) : project.data ? (
            <SubmitForm project={project.data} busy={uploading || runner.isRunning} onSubmit={handleSubmit} />
          ) : (
            <ErrorState error={project.error} onRetry={() => project.refetch()} />
          )}
          {runner.isRunning && (
            <Button variant="link" size="sm" className="mt-2 px-0" onClick={runner.openDrawer}>
              <Eye /> Show live review
            </Button>
          )}
        </CardContent>
      </Card>

      <div className="grid content-start gap-6 lg:col-span-3">
        {doneCount >= 2 && (
          <Card>
            <CardHeader>
              <CardTitle>Score trend</CardTitle>
              <CardDescription>Overall weighted score per review</CardDescription>
            </CardHeader>
            <CardContent>
              <ScoreTrend reviews={list} />
            </CardContent>
          </Card>
        )}
        <Card>
          <CardHeader>
            <CardTitle>Review history</CardTitle>
            <CardDescription>{list.length ? `${list.length} review${list.length === 1 ? "" : "s"}, newest first` : "Reviews will appear here"}</CardDescription>
          </CardHeader>
          <CardContent>
            {lookupError != null && (
              <ErrorState
                error={lookupError}
                title="Couldn't open the review that just finished"
                onRetry={() => {
                  setLookupError(null);
                  reviews.refetch();
                }}
                className="mb-3"
              />
            )}
            {reviews.isLoading ? (
              <div className="grid gap-2">
                {Array.from({ length: 3 }).map((_, i) => (
                  <Skeleton key={i} className="h-14" />
                ))}
              </div>
            ) : reviews.isError ? (
              <ErrorState error={reviews.error} onRetry={() => reviews.refetch()} title="Couldn't load reviews" />
            ) : list.length === 0 ? (
              <EmptyState icon={ClipboardList} title="No reviews yet" description="Submit a PDF, your GitHub repo or a text update. You will get a scored report against your checklist." className="py-10" />
            ) : (
              <ul className="-mx-2.5 grid gap-0.5">
                {list.map((r) => (
                  <HistoryRow key={r.id} r={r} sub={subsById.get(r.submission_id)} projectId={id} />
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>
      {runner.drawer}
    </div>
  );
}
