"use client";

/** Review of a Planner proposal: the proposed milestones on a Gantt chart, then accept or reject. */

import * as React from "react";
import Link from "next/link";
import { CalendarRange, Check, CircleAlert, CircleCheck, ExternalLink, X } from "lucide-react";
import { useProposalDecision } from "@/components/trace/proposal-card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Milestone, PlanProposal } from "@/lib/types";
import { cn, daysBetween, formatShortDate, parseDate, timeAgo } from "@/lib/utils";
import { Gantt, GanttLegend } from "./gantt";

function shift(a: string | undefined, b: string): number | null {
  if (!a) return null;
  return daysBetween(parseDate(a), parseDate(b));
}

function Delta({ days }: { days: number | null }) {
  if (days === null) return <Badge variant="info">New</Badge>;
  if (days === 0) return <span className="text-muted-foreground">-</span>;
  return <span className={cn("font-medium tabular-nums", days > 0 ? "text-amber-600 dark:text-amber-400" : "text-emerald-600 dark:text-emerald-400")}>{days > 0 ? `+${days}d` : `${days}d`}</span>;
}

export function PlanProposalReview({
  projectId,
  proposal,
  current,
  deadline,
  highlighted,
}: {
  projectId: string;
  proposal: PlanProposal;
  current: Milestone[];
  deadline: string;
  highlighted?: boolean;
}) {
  const { accept, reject } = useProposalDecision(projectId);
  const ref = React.useRef<HTMLDivElement>(null);
  const busy = accept.isPending || reject.isPending;
  const plan = proposal.payload;
  const byKey = new Map(current.map((m) => [m.key, m]));
  const removed = current.filter((m) => !plan.milestones.some((p) => p.key === m.key));
  const rows = plan.milestones
    .map((p) => {
      const old = byKey.get(p.key);
      return { p, old, ds: shift(old?.start_date, p.start_date), dd: shift(old?.due_date, p.due_date) };
    })
    .filter((r) => r.ds !== 0 || r.dd !== 0 || r.old?.title !== r.p.title);

  React.useEffect(() => {
    if (highlighted) {
      ref.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      ref.current?.focus({ preventScroll: true });
    }
  }, [highlighted]);

  return (
    <div ref={ref} tabIndex={-1} id={`proposal-${proposal.id}`} className="scroll-mt-20 rounded-xl outline-none">
      <Card className={cn("border-primary/30", highlighted && "ring-2 ring-primary/30")}>
        <CardHeader className="gap-3 border-b pb-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="flex min-w-0 gap-3">
            <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-amber-500/10 text-amber-600 dark:text-amber-400">
              <CalendarRange className="size-4" />
            </span>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-1.5">
                <Badge variant="info">Plan proposal #{proposal.id}</Badge>
                {plan.fits_deadline ? (
                  <Badge variant="success">
                    <CircleCheck /> Fits the deadline
                  </Badge>
                ) : (
                  <Badge variant="danger">
                    <CircleAlert /> Misses the deadline
                  </Badge>
                )}
                <span className="text-xs text-muted-foreground">{timeAgo(proposal.created_at)}</span>
                {proposal.run_id && (
                  <Link prefetch={false} href={`/runs/${proposal.run_id}`} className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground">
                    How it was made <ExternalLink className="size-3" />
                  </Link>
                )}
              </div>
              <h3 className="mt-1 text-sm font-semibold">{proposal.title}</h3>
              {plan.summary && <p className="mt-1 text-[13px] leading-relaxed text-muted-foreground">{plan.summary}</p>}
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button write size="sm" variant="success" loading={accept.isPending} disabled={busy || !plan.milestones.length} onClick={() => accept.mutate({ id: proposal.id })}>
              <Check /> Accept plan
            </Button>
            <Button write size="sm" variant="ghost" loading={reject.isPending} disabled={busy} onClick={() => reject.mutate(proposal.id)}>
              <X /> Reject
            </Button>
          </div>
        </CardHeader>
        <CardContent className="grid gap-4 pt-4">
          {plan.milestones.length ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-xs text-muted-foreground">
                  {plan.milestones.length} milestones · critical path {plan.critical_path.join(" → ") || "-"}
                </p>
                <GanttLegend showStatus={false} />
              </div>
              <Gantt items={plan.milestones} deadline={deadline} proposed />
              {current.length > 0 && (
                <div>
                  <h4 className="mb-2 text-[13px] font-semibold">Changes from the current plan</h4>
                  {rows.length === 0 && removed.length === 0 ? (
                    <p className="text-sm text-muted-foreground">Dates are unchanged.</p>
                  ) : (
                    <div className="rounded-lg border">
                      <Table>
                        <TableHeader>
                          <TableRow>
                            <TableHead>Milestone</TableHead>
                            <TableHead>Start</TableHead>
                            <TableHead>Due</TableHead>
                            <TableHead className="text-right">Shift</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {rows.map(({ p, old, ds, dd }) => (
                            <TableRow key={p.key}>
                              <TableCell className="min-w-44">
                                <span className="mr-1.5 font-mono text-xs text-muted-foreground">{p.key}</span>
                                {p.title}
                              </TableCell>
                              <TableCell className="whitespace-nowrap text-xs">
                                {old && ds !== 0 && <span className="mr-1 text-muted-foreground line-through">{formatShortDate(old.start_date)}</span>}
                                {formatShortDate(p.start_date)}
                              </TableCell>
                              <TableCell className="whitespace-nowrap text-xs">
                                {old && dd !== 0 && <span className="mr-1 text-muted-foreground line-through">{formatShortDate(old.due_date)}</span>}
                                {formatShortDate(p.due_date)}
                              </TableCell>
                              <TableCell className="text-right text-xs">
                                <Delta days={dd} />
                              </TableCell>
                            </TableRow>
                          ))}
                          {removed.map((m) => (
                            <TableRow key={`rm-${m.key}`} className="text-muted-foreground">
                              <TableCell className="line-through">
                                <span className="mr-1.5 font-mono text-xs">{m.key}</span>
                                {m.title}
                              </TableCell>
                              <TableCell className="text-xs">{formatShortDate(m.start_date)}</TableCell>
                              <TableCell className="text-xs">{formatShortDate(m.due_date)}</TableCell>
                              <TableCell className="text-right">
                                <Badge variant="danger">Removed</Badge>
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </div>
                  )}
                </div>
              )}
            </>
          ) : (
            <p className="text-sm text-muted-foreground">This proposal has no milestones.</p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
