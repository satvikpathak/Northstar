"use client";

/** Project Overview tab: health, milestones, nudges with a check-in button, and pending proposals. */

import Link from "next/link";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  BellRing,
  CalendarRange,
  Check,
  CheckCheck,
  ClipboardCheck,
  Database,
  Flag,
  RefreshCw,
  Target,
} from "lucide-react";
import { toast } from "sonner";
import { AgentAvatar } from "@/components/agent-badge";
import { HealthBadge } from "@/components/health";
import { useProjectId } from "@/components/project/use-project-id";
import { ScoreRing } from "@/components/score-ring";
import { ErrorState } from "@/components/states";
import { ProposalCard } from "@/components/trace/proposal-card";
import { DEFAULT_TASKS, useRunAgent } from "@/components/trace/use-run-agent";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { api, isApiError } from "@/lib/api";
import { qk, useProject } from "@/lib/queries";
import type { Milestone, Nudge, ProjectDetail } from "@/lib/types";
import { cn, countdown, daysUntil, formatShortDate, timeAgo } from "@/lib/utils";
import { reviewOutcome } from "@/components/reviews/review-bits";

function computeProgress(p: ProjectDetail): number {
  if (typeof p.progress_pct === "number") return p.progress_pct;
  const ms = p.milestones;
  if (!ms.length) return 0;
  return Math.round((ms.filter((m) => m.status === "done").length / ms.length) * 100);
}

function nextMilestone(ms: Milestone[]): Milestone | undefined {
  return ms.filter((m) => m.status !== "done").sort((a, b) => a.due_date.localeCompare(b.due_date))[0];
}

function Stat({ label, children, footer, href }: { label: string; children: React.ReactNode; footer?: React.ReactNode; href?: string }) {
  const body = (
    <Card className={cn("flex h-full flex-col gap-2 p-4", href && "transition-colors hover:border-primary/30")}>
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      <div className="flex-1">{children}</div>
      {footer && <div className="text-xs text-muted-foreground">{footer}</div>}
    </Card>
  );
  return href ? (
    <Link prefetch={false} href={href} className="rounded-xl outline-none focus-visible:ring-2 focus-visible:ring-ring">
      {body}
    </Link>
  ) : (
    body
  );
}

const NUDGE_TONE: Record<string, string> = {
  on_track: "bg-emerald-500",
  at_risk: "bg-amber-500",
  behind: "bg-red-500",
  unknown: "bg-zinc-400",
};

function NudgeItem({ n, onRead, pending }: { n: Nudge; onRead: () => void; pending: boolean }) {
  return (
    <li className={cn("group relative flex gap-3 rounded-lg p-3 transition-colors", !n.read && "bg-primary/[0.04]")}>
      <span className={cn("mt-1.5 size-2 shrink-0 rounded-full", NUDGE_TONE[n.health] ?? NUDGE_TONE.unknown, n.read && "opacity-40")} aria-hidden />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
          <p className={cn("text-sm", n.read ? "text-muted-foreground" : "font-medium")}>{n.title}</p>
          <Badge variant="outline" className="capitalize">
            {n.kind}
          </Badge>
        </div>
        {n.body && <p className="mt-1 text-[13px] leading-relaxed text-muted-foreground">{n.body}</p>}
        <p className="mt-1.5 text-[11px] text-muted-foreground/80">{timeAgo(n.created_at)}</p>
      </div>
      {!n.read && (
        <Button write size="xs" variant="ghost" onClick={onRead} disabled={pending} className="shrink-0 self-start" aria-label={`Mark "${n.title}" as read`}>
          <Check /> <span className="hidden sm:inline">Mark read</span>
        </Button>
      )}
    </li>
  );
}

export default function OverviewPage() {
  const id = useProjectId();
  const project = useProject(id);
  const qc = useQueryClient();
  const runner = useRunAgent(id);

  const markRead = useMutation({
    mutationFn: (nid: number) => api.nudges.markRead(id, nid, true),
    onMutate: async (nid) => {
      await qc.cancelQueries({ queryKey: qk.project(id) });
      const prev = qc.getQueryData<ProjectDetail>(qk.project(id));
      if (prev) qc.setQueryData<ProjectDetail>(qk.project(id), { ...prev, nudges: prev.nudges.map((n) => (n.id === nid ? { ...n, read: true } : n)) });
      return { prev };
    },
    onError: (e, _nid, ctx) => {
      if (ctx?.prev) qc.setQueryData(qk.project(id), ctx.prev);
      toast.error("Could not update nudge", { description: e.message });
    },
    onSettled: () => {
      qc.invalidateQueries({ queryKey: qk.project(id) });
      qc.invalidateQueries({ queryKey: qk.projects });
    },
  });

  const checkin = useMutation({
    mutationFn: () => api.agents.checkin(id),
    onSuccess: (n) => {
      toast.success("Check-in complete", { description: n?.title });
      qc.invalidateQueries({ queryKey: ["project", id] });
      qc.invalidateQueries({ queryKey: qk.projects });
    },
    onError: (e) => toast.error(isApiError(e, 429) ? "Agent limit reached" : "Check-in failed", { description: e.message }),
  });

  if (project.isLoading) {
    return (
      <div className="grid gap-4">
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-32 rounded-xl" />
          ))}
        </div>
        <div className="grid gap-4 lg:grid-cols-3">
          <Skeleton className="h-80 rounded-xl lg:col-span-2" />
          <Skeleton className="h-80 rounded-xl" />
        </div>
      </div>
    );
  }
  if (project.isError || !project.data) return <ErrorState error={project.error} onRetry={() => project.refetch()} />;

  const p = project.data;
  const progress = computeProgress(p);
  const next = nextMilestone(p.milestones);
  const done = p.milestones.filter((m) => m.status === "done").length;
  const review = p.latest_review;
  const outcome = review ? reviewOutcome(review) : null;
  const unread = p.nudges.filter((n) => !n.read);
  const nudges = [...p.nudges].sort((a, b) => Number(a.read) - Number(b.read) || b.created_at.localeCompare(a.created_at));

  const actions = [
    { key: "scope", label: "Refine scope", desc: "SMART objectives, risks, feasibility", icon: Target, run: () => runner.runSpecialist("scope", DEFAULT_TASKS.scope) },
    { key: "datasets", label: "Find datasets", desc: "Verified datasets and papers", icon: Database, run: () => runner.runSpecialist("datasets", DEFAULT_TASKS.datasets) },
    { key: "planner", label: "Plan milestones", desc: "Gantt fitted to your deadline", icon: CalendarRange, run: () => runner.runSpecialist("planner", DEFAULT_TASKS.planner) },
  ] as const;

  return (
    <div className="grid gap-6">
      <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
        <Stat label="Health" footer={p.last_checkin_at ? `Checked ${timeAgo(p.last_checkin_at)}` : "No check-in yet"}>
          <HealthBadge health={p.health} className="mt-1 text-xs" />
        </Stat>
        <Stat label="Progress" footer={p.milestones.length ? `${done} of ${p.milestones.length} milestones done` : "No plan yet"} href={`/projects/${id}/plan`}>
          <p className="text-2xl font-semibold tracking-tight tabular-nums">{progress}%</p>
          <Progress value={progress} className="mt-2" label="Project progress" />
        </Stat>
        <Stat
          label="Next milestone"
          href={`/projects/${id}/plan`}
          footer={next ? <span className={cn(daysUntil(next.due_date) < 0 && "text-red-500")}>Due {formatShortDate(next.due_date)} · {countdown(next.due_date)}</span> : undefined}
        >
          {next ? (
            <p className="line-clamp-2 text-sm font-medium">
              <span className="mr-1 font-mono text-xs text-muted-foreground">{next.key}</span>
              {next.title}
            </p>
          ) : (
            <p className="text-sm text-muted-foreground">{p.milestones.length ? "All milestones done" : "Plan your milestones"}</p>
          )}
        </Stat>
        <Stat label="Latest review" href={review ? `/projects/${id}/reviews/${review.id}` : `/projects/${id}/reviews`} footer={review && outcome ? `${outcome.label} · ${timeAgo(review.created_at)}` : "Submit progress for a review"}>
          <div className="flex items-center gap-3">
            <ScoreRing value={outcome?.score} size={56} stroke={6} label="Score" />
            {outcome?.score != null && <span className="text-xs text-muted-foreground">/ 100</span>}
          </div>
        </Stat>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader className="gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <CardTitle>Nudges</CardTitle>
              <CardDescription>From autonomous check-ins and reviews</CardDescription>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {unread.length > 1 && (
                <Button write size="xs" variant="ghost" onClick={() => unread.forEach((n) => markRead.mutate(n.id))}>
                  <CheckCheck /> Mark all read
                </Button>
              )}
              <Button write size="sm" variant="outline" onClick={() => checkin.mutate()} loading={checkin.isPending}>
                {!checkin.isPending && <RefreshCw />} Run check-in now
              </Button>
            </div>
          </CardHeader>
          <CardContent>
            {nudges.length === 0 ? (
              // Same editorial style as the mentor's first screen: left-aligned, display type, a numbered hairline list
              // of where nudges come from (the card's own description), instead of a centred icon in a dashed box.
              <div className="py-2">
                <p className="motion-enter flex items-center gap-2 text-xs text-muted-foreground">
                  <BellRing className="size-3.5" aria-hidden />
                  Nudges
                </p>
                <h3 className="motion-enter mt-3 font-display-tight text-[clamp(1.5rem,2.4vw,2rem)]" style={{ "--i": 1 } as React.CSSProperties}>
                  No nudges yet
                </h3>
                <p className="motion-enter mt-2 max-w-md text-sm text-pretty text-muted-foreground" style={{ "--i": 2 } as React.CSSProperties}>
                  The scheduler checks in on your project every week. Run a check-in now to get the first one.
                </p>
                <ol className="mt-5 divide-y border-y text-sm">
                  {[
                    { title: "Check-ins", body: "Every week, or now with Run check-in now" },
                    { title: "Reviews", body: "When you submit progress for a review" },
                  ].map((r, i) => (
                    <li key={r.title} className="motion-enter flex items-baseline gap-4 py-2.5" style={{ "--i": i + 3 } as React.CSSProperties}>
                      <span className="font-mono text-[11px] text-muted-foreground tabular-nums" aria-hidden>
                        0{i + 1}
                      </span>
                      <span className="w-24 shrink-0 font-medium">{r.title}</span>
                      <span className="min-w-0 text-muted-foreground">{r.body}</span>
                    </li>
                  ))}
                </ol>
              </div>
            ) : (
              <ul className="-mx-2 grid gap-1">
                {nudges.map((n) => (
                  <NudgeItem key={n.id} n={n} onRead={() => markRead.mutate(n.id)} pending={markRead.isPending && markRead.variables === n.id} />
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <div className="grid content-start gap-6">
          <Card>
            <CardHeader>
              <CardTitle>Quick actions</CardTitle>
              <CardDescription>Each runs a specialist agent with a live trace</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-2">
              {actions.map((a) => (
                <button
                  key={a.key}
                  onClick={a.run}
                  disabled={runner.isRunning}
                  className="group flex items-center gap-3 rounded-lg border p-2.5 text-left transition-colors outline-none hover:border-primary/30 hover:bg-accent/50 focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
                >
                  <AgentAvatar agent={a.key} className="size-8" />
                  <span className="min-w-0 flex-1">
                    <span className="block text-sm font-medium">{a.label}</span>
                    <span className="block truncate text-xs text-muted-foreground">{a.desc}</span>
                  </span>
                  <ArrowRight className="size-4 text-muted-foreground transition-transform group-hover:translate-x-0.5" />
                </button>
              ))}
              <Link prefetch={false}
                href={`/projects/${id}/reviews`}
                className="group flex items-center gap-3 rounded-lg border p-2.5 text-left transition-colors outline-none hover:border-primary/30 hover:bg-accent/50 focus-visible:ring-2 focus-visible:ring-ring"
              >
                <AgentAvatar agent="reviewer" className="size-8" />
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-medium">Submit for review</span>
                  <span className="block truncate text-xs text-muted-foreground">PDF, GitHub repo or text</span>
                </span>
                <ClipboardCheck className="size-4 text-muted-foreground" />
              </Link>
            </CardContent>
          </Card>

          {p.pending_proposals.length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle>Waiting for your approval</CardTitle>
                <CardDescription>Agents never change your project without you</CardDescription>
              </CardHeader>
              <CardContent className="grid gap-2">
                {p.pending_proposals.map((pr) => (
                  <ProposalCard key={pr.id} projectId={id} proposalId={pr.id} kind={pr.kind} title={pr.title} />
                ))}
              </CardContent>
            </Card>
          )}

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Flag className="size-3.5 text-muted-foreground" /> The idea
              </CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-[13px] leading-relaxed text-muted-foreground">{p.idea}</p>
            </CardContent>
          </Card>
        </div>
      </div>
      {runner.drawer}
    </div>
  );
}
