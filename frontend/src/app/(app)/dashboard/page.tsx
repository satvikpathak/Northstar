"use client";

/** Dashboard: the user's projects with health and next milestone (useProjects), and the New project dialog. */

import * as React from "react";
import Link from "next/link";
import { ArrowUpRight, Bell, CalendarClock, Flag, FolderPlus, Plus } from "lucide-react";
import { HEALTH_COLORS, HealthBadge, StatusBadge } from "@/components/health";
import { NewProjectDialog } from "@/components/project/new-project-dialog";
import { EmptyState, ErrorState, PageHeader } from "@/components/states";
import { Button } from "@/components/ui/button";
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

function ProjectRow({ p, i }: { p: ProjectSummary; i: number }) {
  const next = nextMilestone(p.next_milestone);
  const days = daysUntil(p.deadline);
  return (
    <li className="motion-enter border-t border-foreground/15" style={{ "--i": i } as React.CSSProperties}>
      <Link prefetch={false}
        href={`/projects/${p.id}`}
        className="group relative -mx-3 grid grid-cols-2 gap-x-6 gap-y-4 rounded-lg px-3 py-5 outline-none transition-colors duration-200 hover:bg-foreground/[0.03] focus-visible:ring-2 focus-visible:ring-ring md:grid-cols-[minmax(0,2.2fr)_minmax(0,1fr)_minmax(0,1.3fr)_minmax(0,1fr)] md:items-baseline"
      >
        {/* The health colour as a hairline at the row's edge: the list reads at a glance, the badge says it in words. */}
        <span
          aria-hidden
          className="absolute top-5 bottom-5 left-0 w-0.5 rounded-full opacity-70 transition-opacity group-hover:opacity-100"
          style={{ background: HEALTH_COLORS[p.health] ?? HEALTH_COLORS.unknown }}
        />
        <ArrowUpRight
          aria-hidden
          className="absolute top-5 right-3 size-4 -translate-x-1 translate-y-1 text-muted-foreground opacity-0 transition-[opacity,transform] duration-200 group-hover:translate-x-0 group-hover:translate-y-0 group-hover:opacity-100 group-focus-visible:opacity-100 motion-reduce:transition-none max-md:hidden"
        />
        <div className="col-span-2 min-w-0 md:col-span-1">
          <h3 className="flex items-baseline gap-2 text-[17px] leading-snug font-semibold tracking-tight underline-offset-4 group-hover:underline">
            <span className="line-clamp-2">{p.title}</span>
            {p.open_nudges > 0 && (
              <span className="flex shrink-0 items-center gap-1 rounded-full bg-foreground px-1.5 py-px text-[11px] font-semibold text-background" title={`${p.open_nudges} unread nudges`}>
                <Bell className="size-3" aria-hidden /> {p.open_nudges}
              </span>
            )}
          </h3>
          <p className="mt-1 truncate text-xs text-muted-foreground">{p.course || "No course set"}</p>
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            <HealthBadge health={p.health} />
            <StatusBadge status={p.status} />
          </div>
        </div>
        <div className="col-span-2 md:col-span-1">
          <div className="mb-1.5 flex items-baseline justify-between text-xs">
            <span className="label-muted">Progress</span>
            <span className="text-[15px] font-semibold tracking-tight tabular-nums">{Math.round(p.progress_pct)}%</span>
          </div>
          <Progress value={p.progress_pct} label={`${p.title} progress`} />
        </div>
        <div className="min-w-0 text-xs">
          <span className="label-muted mb-1 flex items-center gap-1.5">
            <Flag className="size-3" aria-hidden /> Next milestone
          </span>
          {next ? (
            <span className="block truncate">
              {next.title}
              {next.due && <span className="text-muted-foreground"> · {formatShortDate(next.due)}</span>}
            </span>
          ) : (
            <span className="text-muted-foreground">None yet</span>
          )}
        </div>
        <div className="text-right text-xs md:pr-6">
          <span className="label-muted mb-1 flex items-center justify-end gap-1.5">
            <CalendarClock className="size-3" aria-hidden /> {formatDate(p.deadline)}
          </span>
          <span className={cn("text-[15px] font-semibold tabular-nums", days < 0 ? "text-red-600 dark:text-red-400" : days <= 14 ? "text-amber-700 dark:text-amber-400" : "text-foreground")}>
            {countdown(p.deadline)}
          </span>
        </div>
      </Link>
    </li>
  );
}

/**
 * Four figures under the greeting, all read from the same project list: how many, how many need attention, unread
 * nudges and the nearest deadline. Ruled like the landing's bands, numbers set large and tabular.
 */
function Summary({ list }: { list: ProjectSummary[] }) {
  const attention = list.filter((p) => p.health === "at_risk" || p.health === "behind").length;
  const unread = list.reduce((s, p) => s + p.open_nudges, 0);
  const open = list.filter((p) => p.status !== "completed");
  // Only projects still running have a deadline ahead of them; with all of them completed the cell says so.
  const soonest = [...open].sort((a, b) => a.deadline.localeCompare(b.deadline))[0];
  const cells: { label: string; value: string; note?: string; href?: string; tone?: string }[] = [
    { label: "Projects", value: String(list.length), note: `${open.length} active` },
    {
      label: "Need attention",
      value: String(attention),
      note: attention ? "at risk or behind" : "all on track or unchecked",
      tone: attention ? "text-red-600 dark:text-red-400" : undefined,
    },
    { label: "Unread nudges", value: String(unread), note: unread ? "from check-ins and reviews" : "all read" },
    {
      label: "Next deadline",
      value: soonest ? countdown(soonest.deadline) : "-",
      note: soonest ? soonest.title : "all projects completed",
      // The project it belongs to is one click away (and its name is a link, like everywhere else it appears).
      href: soonest ? `/projects/${soonest.id}` : undefined,
    },
  ];
  return (
    <dl className="mt-8 grid grid-cols-2 border-y border-foreground/15 lg:grid-cols-4" aria-label="Summary">
      {cells.map((c, i) => (
        <div
          key={c.label}
          className={cn(
            "motion-enter min-w-0 py-4 pr-4 max-lg:[&:nth-child(n+3)]:border-t max-lg:[&:nth-child(n+3)]:border-foreground/10",
            i % 2 === 1 && "border-l border-foreground/10 pl-4",
            i === 2 && "lg:border-l lg:border-foreground/10 lg:pl-4",
          )}
          style={{ "--i": i } as React.CSSProperties}
        >
          <dt className="label-muted">{c.label}</dt>
          <dd className={cn("mt-1.5 text-2xl font-semibold tracking-tight tabular-nums sm:text-[28px]", c.tone)}>{c.value}</dd>
          {c.note && (
            <dd className="mt-0.5 line-clamp-2 text-xs text-muted-foreground sm:line-clamp-none sm:truncate" title={c.note}>
              {c.href ? (
                <Link prefetch={false} href={c.href} className="underline-offset-2 outline-none hover:text-foreground hover:underline focus-visible:ring-2 focus-visible:ring-ring">
                  {c.note}
                </Link>
              ) : (
                c.note
              )}
            </dd>
          )}
        </div>
      ))}
    </dl>
  );
}

/** "Priya Sharma" -> "Priya"; "Dr. Anil Mehta" -> "Dr. Mehta" (a title goes with the surname). */
function shortName(name: string) {
  const parts = name.trim().split(/\s+/);
  if (parts.length > 1 && /^(dr|prof|mr|mrs|ms)\.?$/i.test(parts[0])) return `${parts[0]} ${parts[parts.length - 1]}`;
  return parts[0];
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
        title={user ? `${greeting()}, ${shortName(user.name)}` : greeting()}
        description={
          projects.data
            ? `${list.length} project${list.length === 1 ? "" : "s"} · ${unread} unread nudge${unread === 1 ? "" : "s"}${atRisk ? ` · ${atRisk} need attention` : ""}`
            : "Your projects at a glance"
        }
        actions={
          <Button write onClick={() => setOpen(true)}>
            <Plus /> New project
          </Button>
        }
      />
      {projects.isLoading ? (
        <div className="mt-8 grid grid-cols-2 gap-px border-y border-foreground/15 py-4 lg:grid-cols-4" aria-hidden>
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="grid gap-2 pr-4">
              <Skeleton className="h-3 w-20" />
              <Skeleton className="h-7 w-16" />
            </div>
          ))}
        </div>
      ) : list.length > 0 ? (
        <Summary list={list} />
      ) : null}
      <div className="mt-8">
        {projects.isLoading ? (
          <ul className="border-b border-foreground/15" aria-busy>
            {Array.from({ length: 3 }).map((_, i) => (
              <li key={i} className="grid gap-4 border-t border-foreground/15 py-5 md:grid-cols-[2.2fr_1fr_1.3fr_1fr]">
                <div className="grid gap-2">
                  <Skeleton className="h-5 w-4/5" />
                  <Skeleton className="h-3 w-1/3" />
                </div>
                <Skeleton className="h-1.5 w-full self-center" />
                <Skeleton className="h-8 w-3/4" />
                <Skeleton className="h-8 w-1/2 md:justify-self-end" />
              </li>
            ))}
          </ul>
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
          <ul className="border-b border-foreground/15" aria-label="Your projects">
            {list.map((p, i) => (
              <ProjectRow key={p.id} p={p} i={i} />
            ))}
          </ul>
        )}
      </div>
      <NewProjectDialog open={open} onOpenChange={setOpen} />
    </div>
  );
}
