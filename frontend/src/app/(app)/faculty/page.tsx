"use client";

/** Faculty overview: every project's health and latest review, with filters, a health chart and similar projects. */

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, ArrowUpDown, Search, Users } from "lucide-react";
import { HealthChart } from "@/components/faculty/health-chart";
import { HealthBadge } from "@/components/health";
import { SimilarProjectsPanel } from "@/components/ml/similar-projects-panel";
import { RoleGate } from "@/components/require-auth";
import { scoreColor } from "@/components/score-ring";
import { EmptyState, ErrorState, PageHeader } from "@/components/states";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { qk } from "@/lib/queries";
import type { FacultyProjectRow, Health } from "@/lib/types";
import { cn, countdown, daysUntil, formatDate, formatUsd } from "@/lib/utils";

type SortKey = "title" | "health" | "progress_pct" | "last_review_score" | "deadline" | "runs_cost_usd";
const HEALTH_RANK: Record<string, number> = { behind: 0, at_risk: 1, unknown: 2, on_track: 3 };

/** Owner name plus how many other people are on the project. */
function teamOf(r: FacultyProjectRow): string {
  const owner = r.owner?.name || r.owner?.email || "-";
  const others = Math.max((r.member_count ?? 1) - 1, 0);
  return others ? `${owner} +${others}` : owner;
}

function compare(a: FacultyProjectRow, b: FacultyProjectRow, key: SortKey): number {
  switch (key) {
    case "title":
      return a.title.localeCompare(b.title);
    case "health":
      return (HEALTH_RANK[a.health] ?? 9) - (HEALTH_RANK[b.health] ?? 9);
    case "deadline":
      return a.deadline.localeCompare(b.deadline);
    default:
      return (a[key] ?? -1) - (b[key] ?? -1);
  }
}

function SortHead({ label, k, sort, onSort, className }: { label: string; k: SortKey; sort: { key: SortKey; dir: 1 | -1 }; onSort: (k: SortKey) => void; className?: string }) {
  const active = sort.key === k;
  const Icon = !active ? ArrowUpDown : sort.dir === 1 ? ArrowUp : ArrowDown;
  return (
    <TableHead className={className} aria-sort={active ? (sort.dir === 1 ? "ascending" : "descending") : "none"}>
      <button onClick={() => onSort(k)} className="inline-flex items-center gap-1 rounded outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring">
        {label}
        <Icon className={cn("size-3", !active && "opacity-40")} />
      </button>
    </TableHead>
  );
}

function Score({ value }: { value: number | null }) {
  if (value == null) return <span className="text-muted-foreground">-</span>;
  return <span className={cn("font-semibold tabular-nums", scoreColor(value))}>{Math.round(value)}</span>;
}

function Deadline({ date }: { date: string }) {
  const days = daysUntil(date);
  return (
    <div className="text-xs whitespace-nowrap">
      <div>{formatDate(date)}</div>
      <div className={cn("tabular-nums", days < 0 ? "text-red-500" : days <= 14 ? "text-amber-600 dark:text-amber-400" : "text-muted-foreground")}>{countdown(date)}</div>
    </div>
  );
}

function FacultyOverview() {
  const overview = useQuery({ queryKey: qk.faculty, queryFn: api.faculty.overview });
  const [q, setQ] = React.useState("");
  const [health, setHealth] = React.useState("all");
  const [course, setCourse] = React.useState("all");
  const [sort, setSort] = React.useState<{ key: SortKey; dir: 1 | -1 }>({ key: "health", dir: 1 });

  const rows = React.useMemo(() => overview.data ?? [], [overview.data]);
  const courses = React.useMemo(() => Array.from(new Set(rows.map((r) => r.course).filter(Boolean))).sort(), [rows]);
  const filtered = React.useMemo(() => {
    const needle = q.trim().toLowerCase();
    return rows
      .filter((r) => health === "all" || r.health === health)
      .filter((r) => course === "all" || r.course === course)
      .filter((r) => !needle || r.title.toLowerCase().includes(needle) || teamOf(r).toLowerCase().includes(needle))
      .sort((a, b) => compare(a, b, sort.key) * sort.dir);
  }, [rows, q, health, course, sort]);

  const onSort = (key: SortKey) => setSort((s) => (s.key === key ? { key, dir: s.dir === 1 ? -1 : 1 } : { key, dir: 1 }));

  if (overview.isLoading) {
    return (
      <div className="grid gap-4">
        <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-20 rounded-xl" />
          ))}
        </div>
        <Skeleton className="h-56 rounded-xl" />
        <Skeleton className="h-96 rounded-xl" />
      </div>
    );
  }
  if (overview.isError) return <ErrorState error={overview.error} onRetry={() => overview.refetch()} title="Couldn't load the overview" />;
  if (rows.length === 0) return <EmptyState icon={Users} title="No student projects yet" description="Projects appear here as soon as students create them." />;

  const counts = rows.reduce<Record<Health, number>>((acc, r) => ({ ...acc, [r.health]: (acc[r.health] ?? 0) + 1 }), { on_track: 0, at_risk: 0, behind: 0, unknown: 0 });
  const scored = rows.filter((r) => r.last_review_score != null);
  const avg = scored.length ? scored.reduce((s, r) => s + (r.last_review_score ?? 0), 0) / scored.length : null;
  const cost = rows.reduce((s, r) => s + (r.runs_cost_usd ?? 0), 0);

  const kpis = [
    { label: "Projects", value: String(rows.length) },
    { label: "On track", value: String(counts.on_track), tone: "text-emerald-600 dark:text-emerald-400" },
    { label: "At risk", value: String(counts.at_risk), tone: "text-amber-600 dark:text-amber-400" },
    { label: "Behind", value: String(counts.behind), tone: "text-red-600 dark:text-red-400" },
    { label: "Avg last review", value: avg == null ? "-" : String(Math.round(avg)) },
    { label: "Agent cost", value: formatUsd(cost) },
  ];

  return (
    <div className="grid gap-6">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {kpis.map((k) => (
          <Card key={k.label} className="p-4">
            <p className="text-xs text-muted-foreground">{k.label}</p>
            <p className={cn("mt-1 text-xl font-semibold tracking-tight tabular-nums", k.tone)}>{k.value}</p>
          </Card>
        ))}
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Health distribution</CardTitle>
          <CardDescription>From the latest autonomous check-in of each project</CardDescription>
        </CardHeader>
        <CardContent>
          <HealthChart counts={counts} />
        </CardContent>
      </Card>

      <SimilarProjectsPanel />

      <Card>
        <div className="flex flex-col gap-2 border-b p-4 md:flex-row md:items-center">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search projects or students" className="pl-8" aria-label="Search projects or students" />
          </div>
          <div className="grid grid-cols-2 gap-2 md:flex">
            <Select value={health} onValueChange={setHealth}>
              <SelectTrigger className="md:w-40" aria-label="Filter by health">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All health</SelectItem>
                <SelectItem value="on_track">On track</SelectItem>
                <SelectItem value="at_risk">At risk</SelectItem>
                <SelectItem value="behind">Behind</SelectItem>
                <SelectItem value="unknown">No check-in</SelectItem>
              </SelectContent>
            </Select>
            <Select value={course} onValueChange={setCourse}>
              <SelectTrigger className="md:w-56" aria-label="Filter by course">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All courses</SelectItem>
                {courses.map((c) => (
                  <SelectItem key={c} value={c}>
                    {c}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </div>

        {filtered.length === 0 ? (
          <p className="p-8 text-center text-[13px] text-muted-foreground">No projects match these filters.</p>
        ) : (
          <>
            <ul className="grid divide-y md:hidden">
              {filtered.map((r) => (
                <li key={r.id}>
                  <Link prefetch={false} href={`/projects/${r.id}`} className="grid gap-2 p-4 outline-none hover:bg-muted/40 focus-visible:bg-muted/60">
                    <div className="flex items-start justify-between gap-2">
                      <p className="text-sm font-medium">{r.title}</p>
                      <Score value={r.last_review_score} />
                    </div>
                    <p className="text-xs text-muted-foreground">{teamOf(r)}</p>
                    <div className="flex items-center gap-2">
                      <HealthBadge health={r.health} />
                      <span className="ml-auto text-xs text-muted-foreground">{countdown(r.deadline)}</span>
                    </div>
                    <Progress value={r.progress_pct} label={`${r.title} progress`} />
                  </Link>
                </li>
              ))}
            </ul>
            <div className="hidden md:block">
              <Table>
                <TableHeader>
                  <TableRow className="hover:bg-transparent">
                    <SortHead label="Project" k="title" sort={sort} onSort={onSort} />
                    <TableHead>Team</TableHead>
                    <SortHead label="Health" k="health" sort={sort} onSort={onSort} />
                    <SortHead label="Progress" k="progress_pct" sort={sort} onSort={onSort} />
                    <SortHead label="Last review" k="last_review_score" sort={sort} onSort={onSort} className="text-right" />
                    <SortHead label="Deadline" k="deadline" sort={sort} onSort={onSort} />
                    <SortHead label="Agent cost" k="runs_cost_usd" sort={sort} onSort={onSort} className="text-right" />
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {filtered.map((r) => (
                    <TableRow key={r.id}>
                      <TableCell className="max-w-72">
                        <Link prefetch={false} href={`/projects/${r.id}`} className="line-clamp-2 font-medium underline-offset-4 outline-none hover:underline focus-visible:underline">
                          {r.title}
                        </Link>
                        <div className="text-xs text-muted-foreground">{r.course}</div>
                      </TableCell>
                      <TableCell className="max-w-44 text-xs text-muted-foreground">
                        <span className="line-clamp-2">{teamOf(r)}</span>
                      </TableCell>
                      <TableCell>
                        <HealthBadge health={r.health} />
                      </TableCell>
                      <TableCell className="min-w-32">
                        <div className="flex items-center gap-2">
                          <Progress value={r.progress_pct} className="w-20" label={`${r.title} progress`} />
                          <span className="text-xs tabular-nums">{Math.round(r.progress_pct)}%</span>
                        </div>
                      </TableCell>
                      <TableCell className="text-right">
                        <Score value={r.last_review_score} />
                      </TableCell>
                      <TableCell>
                        <Deadline date={r.deadline} />
                      </TableCell>
                      <TableCell className="text-right font-mono text-xs tabular-nums">{formatUsd(r.runs_cost_usd)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </>
        )}
      </Card>
    </div>
  );
}

export default function FacultyPage() {
  return (
    <div className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 lg:py-10">
      <PageHeader title="Faculty overview" description="Every project's health, progress and latest review in one place." className="mb-8" />
      <RoleGate roles={["faculty", "admin"]}>
        <FacultyOverview />
      </RoleGate>
    </div>
  );
}
