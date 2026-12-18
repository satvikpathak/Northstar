"use client";

/** Project Activity tab: the project's agent runs (api.runs.list) with an agent filter; a row opens /runs/[id]. */

import * as React from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Activity, CornerDownRight } from "lucide-react";
import { AgentBadge } from "@/components/agent-badge";
import { RunStatusBadge } from "@/components/health";
import { useProjectId } from "@/components/project/use-project-id";
import { EmptyState, ErrorState } from "@/components/states";
import { Card } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { AGENT_ORDER, agentMeta } from "@/lib/agents";
import { api } from "@/lib/api";
import { qk } from "@/lib/queries";
import type { AgentRun } from "@/lib/types";
import { durationBetween, formatDateTime, formatDuration, formatTokens, formatUsd, timeAgo, titleCase } from "@/lib/utils";
import { startRouteProgress } from "@/lib/route-progress";

/** Order runs newest first, with delegated children directly under their parent. */
function nest(runs: AgentRun[]): { run: AgentRun; depth: number }[] {
  const ids = new Set(runs.map((r) => r.id));
  const children = new Map<number, AgentRun[]>();
  for (const r of runs) {
    if (r.parent_run_id != null && ids.has(r.parent_run_id)) {
      const list = children.get(r.parent_run_id) ?? [];
      list.push(r);
      children.set(r.parent_run_id, list);
    }
  }
  const out: { run: AgentRun; depth: number }[] = [];
  const visit = (r: AgentRun, depth: number) => {
    out.push({ run: r, depth });
    for (const c of (children.get(r.id) ?? []).sort((a, b) => a.started_at.localeCompare(b.started_at))) visit(c, depth + 1);
  };
  runs
    .filter((r) => r.parent_run_id == null || !ids.has(r.parent_run_id))
    .sort((a, b) => b.started_at.localeCompare(a.started_at))
    .forEach((r) => visit(r, 0));
  return out;
}

function Totals({ items }: { items: { label: string; value: string }[] }) {
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      {items.map((i) => (
        <Card key={i.label} className="p-4">
          <p className="text-xs text-muted-foreground">{i.label}</p>
          <p className="mt-1 text-xl font-semibold tracking-tight tabular-nums">{i.value}</p>
        </Card>
      ))}
    </div>
  );
}

export default function ActivityPage() {
  const id = useProjectId();
  const router = useRouter();
  const runs = useQuery({ queryKey: qk.runs(id), queryFn: () => api.runs.list(id) });
  const [agent, setAgent] = React.useState("all");

  if (runs.isLoading) {
    return (
      <div className="grid gap-4">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-20 rounded-xl" />
          ))}
        </div>
        <Skeleton className="h-96 rounded-xl" />
      </div>
    );
  }
  if (runs.isError || !runs.data) return <ErrorState error={runs.error} onRetry={() => runs.refetch()} title="Couldn't load agent activity" />;

  const { totals } = runs.data;
  const all = runs.data.runs;
  const filtered = agent === "all" ? all : all.filter((r) => r.agent === agent);
  const rows = nest(filtered);
  const agents = Array.from(new Set([...AGENT_ORDER.filter((a) => all.some((r) => r.agent === a)), ...all.map((r) => r.agent)]));

  return (
    <div className="grid gap-6">
      <Totals
        items={[
          { label: "Agent runs", value: String(totals.runs) },
          { label: "Input tokens", value: formatTokens(totals.input_tokens) },
          { label: "Output tokens", value: formatTokens(totals.output_tokens) },
          { label: "Total cost", value: formatUsd(totals.cost_usd) },
        ]}
      />
      <Card>
        <div className="flex flex-col gap-3 border-b p-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-sm font-semibold tracking-tight">Agent runs</h2>
            <p className="text-[13px] text-muted-foreground">Every agent answer keeps its steps. Open one to see how it got there.</p>
          </div>
          <Select value={agent} onValueChange={setAgent}>
            <SelectTrigger className="w-full sm:w-48" aria-label="Filter by agent">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All agents</SelectItem>
              {agents.map((a) => (
                <SelectItem key={a} value={a}>
                  {agentMeta(a).name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        {all.length === 0 ? (
          <EmptyState
            icon={Activity}
            title="No agent runs yet"
            description="Chat with the mentor or run a quick action from the overview to start."
            action={
              <Link prefetch={false} href={`/projects/${id}/mentor`} className="text-sm font-medium text-primary underline-offset-4 hover:underline">
                Open the mentor
              </Link>
            }
            className="m-4 border-0"
          />
        ) : rows.length === 0 ? (
          <p className="p-6 text-center text-[13px] text-muted-foreground">No runs for this agent.</p>
        ) : (
          <>
          {/* Phones: one card per run, every figure on its own line, instead of a table squeezed to 390 px. */}
          <ul className="grid divide-y sm:hidden" aria-label="Agent runs">
            {rows.map(({ run: r, depth }) => (
              <li key={r.id}>
                <Link
                  prefetch={false}
                  href={`/runs/${r.id}`}
                  onClick={(e) => {
                    // A modified click opens a new tab: this one does not navigate, so no progress bar here.
                    if (e.button === 0 && !(e.metaKey || e.ctrlKey || e.shiftKey || e.altKey)) startRouteProgress();
                  }}
                  className="grid gap-2 px-4 py-3.5 outline-none transition-colors active:bg-muted/60 focus-visible:bg-muted/60"
                  style={{ paddingLeft: 16 + depth * 16 }}
                >
                  <span className="flex items-center justify-between gap-2">
                    <span className="flex min-w-0 items-center gap-1.5">
                      {depth > 0 && <CornerDownRight className="size-3.5 shrink-0 text-muted-foreground" />}
                      <AgentBadge agent={r.agent} />
                    </span>
                    <RunStatusBadge status={r.status} />
                  </span>
                  {r.task && <span className="line-clamp-2 text-[13px] leading-snug">{r.task}</span>}
                  <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-muted-foreground">
                    <span className="font-mono tabular-nums">
                      {formatTokens(r.input_tokens)} / {formatTokens(r.output_tokens)} tok
                    </span>
                    <span className="font-mono tabular-nums">{formatUsd(r.cost_usd)}</span>
                    <span>{titleCase(r.trigger)}</span>
                    <span className="ml-auto" title={formatDateTime(r.started_at)}>
                      {timeAgo(r.started_at)}
                    </span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
          <Table className="max-sm:hidden">
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead>Agent</TableHead>
                <TableHead className="hidden md:table-cell">Task</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="hidden sm:table-cell">Trigger</TableHead>
                <TableHead className="text-right">Tokens</TableHead>
                <TableHead className="text-right">Cost</TableHead>
                <TableHead className="hidden text-right lg:table-cell">Duration</TableHead>
                <TableHead className="hidden text-right sm:table-cell">Started</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map(({ run: r, depth }) => (
                <TableRow
                  key={r.id}
                  tabIndex={0}
                  role="link"
                  aria-label={`Open ${agentMeta(r.agent).name} run ${r.id}`}
                  className="cursor-pointer focus-visible:bg-muted/60 focus-visible:outline-none"
                  onClick={() => {
                    startRouteProgress();
                    router.push(`/runs/${r.id}`);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      startRouteProgress();
                      router.push(`/runs/${r.id}`);
                    }
                  }}
                >
                  <TableCell>
                    <div className="flex items-center gap-1.5" style={{ paddingLeft: depth * 18 }}>
                      {depth > 0 && <CornerDownRight className="size-3.5 shrink-0 text-muted-foreground" />}
                      <AgentBadge agent={r.agent} />
                    </div>
                  </TableCell>
                  <TableCell className="hidden max-w-xs md:table-cell">
                    <span className="line-clamp-1 text-[13px]" title={r.task}>
                      {r.task || <span className="text-muted-foreground">-</span>}
                    </span>
                  </TableCell>
                  <TableCell>
                    <RunStatusBadge status={r.status} />
                  </TableCell>
                  <TableCell className="hidden text-xs text-muted-foreground sm:table-cell">{titleCase(r.trigger)}</TableCell>
                  <TableCell className="text-right font-mono text-xs tabular-nums">
                    {formatTokens(r.input_tokens)}
                    <span className="text-muted-foreground"> / </span>
                    {formatTokens(r.output_tokens)}
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs tabular-nums">{formatUsd(r.cost_usd)}</TableCell>
                  <TableCell className="hidden text-right font-mono text-xs text-muted-foreground tabular-nums lg:table-cell">
                    {r.status === "running" ? "running" : formatDuration(durationBetween(r.started_at, r.finished_at))}
                  </TableCell>
                  <TableCell className="hidden text-right text-xs whitespace-nowrap text-muted-foreground sm:table-cell" title={formatDateTime(r.started_at)}>
                    {timeAgo(r.started_at)}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          </>
        )}
      </Card>
    </div>
  );
}
