"use client";

/** Plan tab: Gantt chart and milestone list, the Planner's pending proposals, and a button to run the Planner. */

import * as React from "react";
import { useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, CalendarRange, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { Gantt, GanttLegend } from "@/components/plan/gantt";
import { MilestoneList } from "@/components/plan/milestone-list";
import { PlanProposalReview } from "@/components/plan/plan-proposal-review";
import { useProjectId } from "@/components/project/use-project-id";
import { EmptyState, ErrorState, SectionTitle } from "@/components/states";
import { DEFAULT_TASKS, useRunAgent } from "@/components/trace/use-run-agent";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { qk, useProject } from "@/lib/queries";
import type { Milestone, MilestoneStatus, PlanProposal } from "@/lib/types";

function slug(s: string) {
  return (
    s
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "")
      .slice(0, 40) || "project"
  );
}

export function PlanView() {
  const id = useProjectId();
  const params = useSearchParams();
  const focusProposal = Number(params.get("proposal")) || null;
  const qc = useQueryClient();
  const runner = useRunAgent(id);
  const project = useProject(id);
  const milestones = useQuery({ queryKey: qk.milestones(id), queryFn: () => api.milestones.list(id) });
  const proposals = useQuery({ queryKey: qk.proposals(id), queryFn: () => api.proposals.list(id) });
  const [downloading, setDownloading] = React.useState(false);

  const setStatus = useMutation({
    mutationFn: ({ m, status }: { m: Milestone; status: MilestoneStatus }) => api.milestones.update(id, m.id, { status }),
    onMutate: async ({ m, status }) => {
      await qc.cancelQueries({ queryKey: qk.milestones(id) });
      const prev = qc.getQueryData<Milestone[]>(qk.milestones(id));
      qc.setQueryData<Milestone[]>(qk.milestones(id), (old) => old?.map((x) => (x.id === m.id ? { ...x, status } : x)));
      return { prev };
    },
    onSuccess: (_r, { m, status }) => {
      if (status === "done") toast.success(`${m.key} marked done`);
    },
    onError: (e, _v, ctx) => {
      if (ctx?.prev) qc.setQueryData(qk.milestones(id), ctx.prev);
      toast.error("Could not update milestone", { description: e.message });
    },
    onSettled: () => {
      qc.invalidateQueries({ queryKey: qk.project(id) });
      qc.invalidateQueries({ queryKey: qk.projects });
    },
  });

  async function downloadIcs() {
    setDownloading(true);
    try {
      const text = await api.milestones.ics(id);
      const blob = new Blob([text], { type: "text/calendar;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${slug(project.data?.title.split(":")[0] ?? "project")}-plan.ics`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      toast.success("Calendar downloaded", { description: "Import the .ics file into Google Calendar or Outlook." });
    } catch (e) {
      toast.error("Could not download calendar", { description: e instanceof Error ? e.message : undefined });
    } finally {
      setDownloading(false);
    }
  }

  const list = [...(milestones.data ?? [])].sort((a, b) => a.start_date.localeCompare(b.start_date));
  const drafts = (proposals.data ?? []).filter((p): p is PlanProposal => p.kind === "plan" && p.status === "draft");
  const plan = () => runner.runSpecialist("planner", DEFAULT_TASKS.planner);
  const done = list.filter((m) => m.status === "done").length;
  const effort = list.reduce((s, m) => s + m.effort_hours, 0);
  const doneEffort = list.filter((m) => m.status === "done").reduce((s, m) => s + m.effort_hours, 0);
  const critical = list.filter((m) => m.on_critical_path).map((m) => m.key);

  const loading = milestones.isLoading || proposals.isLoading;
  return (
    <div className="grid gap-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-base font-semibold tracking-tight">Milestone plan</h2>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {list.length
              ? `${done} of ${list.length} done · ${doneEffort} of ${effort} h · critical path ${critical.join(" → ") || "-"}`
              : "Dependencies, effort and the critical path, fitted to your deadline"}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {list.length > 0 && (
            <Button variant="outline" size="sm" onClick={downloadIcs} loading={downloading}>
              {!downloading && <Download />} Download .ics
            </Button>
          )}
          <Button size="sm" onClick={plan} loading={runner.isRunning}>
            {!runner.isRunning && <Sparkles />} Plan milestones
          </Button>
        </div>
      </div>

      {proposals.isError && <ErrorState error={proposals.error} onRetry={() => proposals.refetch()} title="Couldn't load proposals" className="py-6" />}
      {/* Proposals and milestones appear together (one skeleton until both load), so nothing jumps. */}
      {!loading && drafts.map((p) => (
        <PlanProposalReview key={p.id} projectId={id} proposal={p} current={list} deadline={project.data?.deadline ?? p.payload.milestones.at(-1)?.due_date ?? ""} highlighted={focusProposal === p.id} />
      ))}

      {loading ? (
        <div className="grid gap-4">
          <Skeleton className="h-72 rounded-xl" />
          <Skeleton className="h-24 rounded-xl" />
          <Skeleton className="h-24 rounded-xl" />
        </div>
      ) : milestones.isError ? (
        <ErrorState error={milestones.error} onRetry={() => milestones.refetch()} title="Couldn't load milestones" />
      ) : list.length === 0 ? (
        drafts.length ? null : (
          <EmptyState
            icon={CalendarRange}
            title="No milestones yet"
            description="The Milestone Planner breaks your scope into milestones with dependencies and effort, then a scheduler fits them to your deadline and finds the critical path."
            action={
              <Button onClick={plan} loading={runner.isRunning}>
                {!runner.isRunning && <Sparkles />} Plan milestones
              </Button>
            }
          />
        )
      ) : (
        <>
          <section>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <SectionTitle>Timeline</SectionTitle>
              <GanttLegend />
            </div>
            <Gantt items={list} deadline={project.data?.deadline} projectStart={project.data?.start_date} />
            <div className="mt-3 flex items-center gap-3">
              <span className="text-xs text-muted-foreground">Effort completed</span>
              <Progress value={effort ? (doneEffort / effort) * 100 : 0} className="max-w-xs" label="Effort completed" />
              <span className="text-xs font-medium tabular-nums">{effort ? Math.round((doneEffort / effort) * 100) : 0}%</span>
            </div>
          </section>
          <section>
            <SectionTitle>Milestones</SectionTitle>
            <MilestoneList milestones={list} pendingId={setStatus.isPending ? setStatus.variables?.m.id : null} onStatus={(m, status) => setStatus.mutate({ m, status })} />
          </section>
        </>
      )}
      {runner.drawer}
    </div>
  );
}
