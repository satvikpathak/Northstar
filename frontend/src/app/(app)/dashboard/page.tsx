"use client";

import * as React from "react";
import Link from "next/link";
import { Bell, CalendarClock, Flag, FolderPlus, Plus } from "lucide-react";
import { HealthBadge, StatusBadge } from "@/components/health";
import { NewProjectDialog } from "@/components/project/new-project-dialog";
import { EmptyState, ErrorState, PageHeader } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { useAuth } from "@/lib/auth";
import { useProjects } from "@/lib/queries";
import type { NextMilestone, ProjectSummary } from "@/lib/types";
import { cn, countdown, daysUntil, formatDate, formatShortDate } from "@/lib/utils";

function nextMilestone(m: NextMilestone): { title: string; due?: string } | null {
  if (!m) return null;
  if (typeof m === "string") return { title: m };
  return { title: m.key ? `${m.key} · ${m.title}` : m.title, due: m.due_date };
}

function ProjectCard({ p }: { p: ProjectSummary }) {
  const next = nextMilestone(p.next_milestone);
  const days = daysUntil(p.deadline);
  return (
    <Link prefetch={false} href={`/projects/${p.id}`} className="group rounded-xl outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background">
      <Card className="flex h-full flex-col gap-4 p-5 transition-[border-color,box-shadow] group-hover:border-primary/30 group-hover:shadow-md">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 className="line-clamp-2 text-[15px] leading-snug font-semibold tracking-tight">{p.title}</h3>
            <p className="mt-1 truncate text-xs text-muted-foreground">{p.course || "No course set"}</p>
          </div>
          {p.open_nudges > 0 && (
            <span className="flex shrink-0 items-center gap-1 rounded-full bg-primary/10 px-2 py-0.5 text-[11px] font-semibold text-primary" title={`${p.open_nudges} unread nudges`}>
              <Bell className="size-3" /> {p.open_nudges}
            </span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <HealthBadge health={p.health} />
          <StatusBadge status={p.status} />
        </div>
        <div>
          <div className="mb-1.5 flex items-center justify-between text-xs">
            <span className="text-muted-foreground">Progress</span>
            <span className="font-medium tabular-nums">{Math.round(p.progress_pct)}%</span>
          </div>
          <Progress value={p.progress_pct} label={`${p.title} progress`} />
        </div>
        <div className="mt-auto grid gap-2 border-t pt-3 text-xs">
          <div className="flex items-center gap-2 text-muted-foreground">
            <Flag className="size-3.5 shrink-0" />
            {next ? (
              <span className="min-w-0 truncate">
                <span className="text-foreground">{next.title}</span>
                {next.due && <span> · {formatShortDate(next.due)}</span>}
              </span>
            ) : (
              <span>No milestones yet</span>
            )}
          </div>
          <div className="flex items-center gap-2 text-muted-foreground">
            <CalendarClock className="size-3.5 shrink-0" />
            <span>{formatDate(p.deadline)}</span>
            <span className={cn("ml-auto font-medium tabular-nums", days < 0 ? "text-red-500" : days <= 14 ? "text-amber-600 dark:text-amber-400" : "text-foreground")}>
              {countdown(p.deadline)}
            </span>
          </div>
        </div>
      </Card>
    </Link>
  );
}

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

export default function DashboardPage() {
  const { user } = useAuth();
  const projects = useProjects();
  const [open, setOpen] = React.useState(false);
  const list = projects.data ?? [];
  const unread = list.reduce((s, p) => s + p.open_nudges, 0);
  const atRisk = list.filter((p) => p.health === "at_risk" || p.health === "behind").length;

  return (
    <div className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 lg:py-10">
      <PageHeader
        title={`${greeting()}, ${user?.name.split(" ")[0] ?? ""}`}
        description={
          projects.data
            ? `${list.length} project${list.length === 1 ? "" : "s"} · ${unread} unread nudge${unread === 1 ? "" : "s"}${atRisk ? ` · ${atRisk} need attention` : ""}`
            : "Your projects at a glance"
        }
        actions={
          <Button onClick={() => setOpen(true)}>
            <Plus /> New project
          </Button>
        }
      />
      <div className="mt-8">
        {projects.isLoading ? (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {Array.from({ length: 3 }).map((_, i) => (
              <Card key={i} className="grid gap-4 p-5">
                <Skeleton className="h-5 w-4/5" />
                <Skeleton className="h-3 w-1/3" />
                <div className="flex gap-2">
                  <Skeleton className="h-5 w-20 rounded-full" />
                  <Skeleton className="h-5 w-16 rounded-full" />
                </div>
                <Skeleton className="h-1.5 w-full" />
                <Skeleton className="h-10 w-full" />
              </Card>
            ))}
          </div>
        ) : projects.isError ? (
          <ErrorState error={projects.error} onRetry={() => projects.refetch()} title="Couldn't load your projects" />
        ) : list.length === 0 ? (
          <EmptyState
            icon={FolderPlus}
            title="No projects yet"
            description="Create a project with a rough idea. The Scope Refiner will turn it into a SMART scope, then the planner builds your timeline."
            action={
              <Button onClick={() => setOpen(true)}>
                <Plus /> Create your first project
              </Button>
            }
          />
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {list.map((p) => (
              <ProjectCard key={p.id} p={p} />
            ))}
          </div>
        )}
      </div>
      <NewProjectDialog open={open} onOpenChange={setOpen} />
    </div>
  );
}
