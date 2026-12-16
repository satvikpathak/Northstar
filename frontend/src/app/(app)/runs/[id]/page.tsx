"use client";

/** One agent run: its saved trace (runFromSteps), with delegated child runs loaded on demand. */

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft, FileSearch, LoaderCircle } from "lucide-react";
import { AgentAvatar } from "@/components/agent-badge";
import { RunStatusBadge } from "@/components/health";
import { Markdown } from "@/components/markdown";
import { EmptyState, ErrorState } from "@/components/states";
import { Trace } from "@/components/trace/trace";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { agentMeta } from "@/lib/agents";
import { api, isApiError } from "@/lib/api";
import { qk } from "@/lib/queries";
import { runFromSteps } from "@/lib/trace";
import { durationBetween, formatDateTime, formatDuration, formatTokens, formatUsd, titleCase } from "@/lib/utils";

function useRun(runId: string | number) {
  return useQuery({
    queryKey: qk.run(runId),
    queryFn: () => api.runs.get(runId),
    refetchInterval: (q) => (q.state.data?.status === "running" ? 2500 : false),
  });
}

/** A delegated child run, loaded when its block is expanded. */
function ChildRun({ runId, projectId }: { runId: number; projectId?: string }) {
  const run = useRun(runId);
  const renderChild = React.useCallback((id: number) => <ChildRun runId={id} projectId={projectId} />, [projectId]);
  if (run.isLoading) {
    return (
      <div className="flex items-center gap-2 text-xs text-muted-foreground">
        <LoaderCircle className="size-3.5 animate-spin" /> Loading the agent&apos;s steps…
      </div>
    );
  }
  if (run.isError || !run.data) return <p className="text-xs text-destructive">Couldn&apos;t load these steps.</p>;
  const node = runFromSteps(run.data, run.data.steps);
  return <Trace node={node} projectId={projectId} nested thinkingOpen renderChild={renderChild} />;
}

function Meta({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-[11px] text-muted-foreground">{label}</dt>
      <dd className="mt-0.5 truncate font-mono text-[13px] tabular-nums">{children}</dd>
    </div>
  );
}

export default function RunDetailPage() {
  const { id } = useParams<{ id: string }>();
  const run = useRun(id);
  const projectId = run.data?.project_id != null ? String(run.data.project_id) : undefined;
  const renderChild = React.useCallback((cid: number) => <ChildRun runId={cid} projectId={projectId} />, [projectId]);

  const back = (
    <Button variant="ghost" size="sm" asChild className="-ml-2 w-fit">
      <Link prefetch={false} href={projectId ? `/projects/${projectId}/activity` : "/dashboard"}>
        <ArrowLeft /> {projectId ? "Project activity" : "Back"}
      </Link>
    </Button>
  );

  if (run.isLoading) {
    return (
      <div className="mx-auto grid w-full max-w-4xl gap-4 px-4 py-6 sm:px-6">
        <Skeleton className="h-8 w-40" />
        <Skeleton className="h-36 rounded-xl" />
        <Skeleton className="h-96 rounded-xl" />
      </div>
    );
  }
  if (run.isError || !run.data) {
    return (
      <div className="mx-auto grid w-full max-w-4xl gap-4 px-4 py-6 sm:px-6">
        {back}
        {isApiError(run.error, 404) ? (
          <EmptyState icon={FileSearch} title="Run not found" description="This run does not exist or belongs to a project you can't see." />
        ) : (
          <ErrorState error={run.error} onRetry={() => run.refetch()} title="Couldn't load this run" />
        )}
      </div>
    );
  }

  const r = run.data;
  const m = agentMeta(r.agent);
  const node = runFromSteps(r, r.steps);
  const toolCalls = r.steps.filter((s) => s.type === "tool_call").length;
  const textShown = node.items.some((i) => i.kind === "text");

  return (
    <div className="mx-auto grid w-full max-w-4xl gap-6 px-4 py-6 sm:px-6 lg:py-8">
      {back}
      <Card>
        <div className="flex flex-col gap-4 p-5 sm:p-6">
          <div className="flex flex-wrap items-start gap-3">
            <AgentAvatar agent={r.agent} className="size-10 rounded-xl [&_svg]:size-5" />
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-lg font-semibold tracking-tight">{m.name}</h1>
                <RunStatusBadge status={r.status} />
              </div>
              {r.task && <p className="mt-1 text-sm text-muted-foreground">{r.task}</p>}
              {r.parent_run_id != null && (
                <Link prefetch={false} href={`/runs/${r.parent_run_id}`} className="mt-1 inline-block text-xs text-primary underline-offset-4 hover:underline">
                  Asked by another agent: see its steps
                </Link>
              )}
            </div>
          </div>
          <dl className="grid grid-cols-2 gap-x-4 gap-y-3 border-t pt-4 sm:grid-cols-4">
            <Meta label="Model">{r.model || "-"}</Meta>
            <Meta label="Trigger">{titleCase(r.trigger)}</Meta>
            <Meta label="Started">{formatDateTime(r.started_at)}</Meta>
            <Meta label="Duration">{r.status === "running" ? "running" : formatDuration(durationBetween(r.started_at, r.finished_at))}</Meta>
            <Meta label="Tokens in / out">
              {formatTokens(r.input_tokens)} / {formatTokens(r.output_tokens)}
            </Meta>
            <Meta label="Cache read">{formatTokens(r.cache_read_tokens)}</Meta>
            <Meta label="Cost">{formatUsd(r.cost_usd)}</Meta>
            <Meta label="Steps · tool calls">
              {r.steps.length} · {toolCalls}
            </Meta>
          </dl>
        </div>
      </Card>

      {r.error && (
        <div role="alert" className="flex items-start gap-2 rounded-xl border border-red-500/30 bg-red-500/5 p-4 text-sm text-red-700 dark:text-red-400">
          <AlertTriangle className="mt-0.5 size-4 shrink-0" />
          <pre className="font-sans whitespace-pre-wrap">{r.error}</pre>
        </div>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Trace</CardTitle>
        </CardHeader>
        <CardContent>
          {node.items.length === 0 ? (
            <p className="text-[13px] text-muted-foreground">{r.status === "running" ? "Waiting for the first step…" : "No steps were recorded for this run."}</p>
          ) : (
            <ol className="relative grid gap-3 border-l pl-5">
              {node.items.map((item, i) => (
                <li key={item.id} className="relative">
                  <span className="absolute top-1.5 -left-[25px] grid size-2.5 place-items-center rounded-full border-2 border-background bg-muted-foreground/40" aria-hidden />
                  <span className="sr-only">Step {i + 1}</span>
                  <Trace node={{ ...node, items: [item] }} projectId={projectId} thinkingOpen renderChild={renderChild} />
                </li>
              ))}
            </ol>
          )}
        </CardContent>
      </Card>

      {r.final_text && !textShown && (
        <Card>
          <CardHeader>
            <CardTitle>Final answer</CardTitle>
          </CardHeader>
          <CardContent>
            <Markdown>{r.final_text}</Markdown>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
