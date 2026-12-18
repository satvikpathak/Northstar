"use client";

/** Milestone list of the plan tab: due dates, countdowns and a status toggle per milestone. */

import { Check, Circle, CircleDot, Clock, Flame, GitMerge, Package } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { Milestone, MilestoneStatus } from "@/lib/types";
import { cn, countdown, daysUntil, formatShortDate } from "@/lib/utils";
import { READ_ONLY_HINT, useReadOnly } from "@/lib/read-only";

const STATUSES: { value: MilestoneStatus; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { value: "todo", label: "To do", icon: Circle },
  { value: "in_progress", label: "In progress", icon: CircleDot },
  { value: "done", label: "Done", icon: Check },
];

function StatusToggle({ value, onChange, disabled, label }: { value: MilestoneStatus; onChange: (s: MilestoneStatus) => void; disabled?: boolean; label: string }) {
  const readOnly = useReadOnly();
  return (
    <div role="radiogroup" aria-label={`Status of ${label}`} title={readOnly ? READ_ONLY_HINT : undefined} className="inline-flex rounded-lg border bg-muted/40 p-0.5">
      {STATUSES.map((s) => {
        const active = s.value === value;
        const Icon = s.icon;
        return (
          <button
            key={s.value}
            role="radio"
            aria-checked={active}
            disabled={disabled || readOnly}
            onClick={() => !active && onChange(s.value)}
            className={cn(
              "touch-target inline-flex h-7 items-center justify-center gap-1 rounded-md px-2 max-sm:h-10 max-sm:min-w-11 text-xs font-medium text-muted-foreground transition-colors outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60",
              active && s.value === "done" && "bg-emerald-500 text-white shadow-sm hover:text-white",
              active && s.value === "in_progress" && "bg-primary text-primary-foreground shadow-sm hover:text-primary-foreground",
              active && s.value === "todo" && "bg-card text-foreground shadow-sm",
            )}
          >
            <Icon className="size-3.5" />
            <span className="hidden sm:inline">{s.label}</span>
          </button>
        );
      })}
    </div>
  );
}

export function MilestoneList({ milestones, onStatus, pendingId }: { milestones: Milestone[]; onStatus: (m: Milestone, s: MilestoneStatus) => void; pendingId?: number | null }) {
  return (
    <ol className="grid gap-3">
      {milestones.map((m) => {
        const days = daysUntil(m.due_date);
        const overdue = m.status !== "done" && days < 0;
        return (
          <li key={m.id} className={cn("rounded-xl border bg-card p-4", m.status === "done" && "bg-muted/30")}>
            <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="font-mono text-xs font-semibold text-muted-foreground">{m.key}</span>
                  <h4 className={cn("text-sm font-semibold", m.status === "done" && "text-muted-foreground line-through decoration-muted-foreground/40")}>{m.title}</h4>
                  {m.on_critical_path && (
                    <Badge variant="danger">
                      <Flame /> Critical
                    </Badge>
                  )}
                </div>
                <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
                  <span className="inline-flex items-center gap-1">
                    <Clock className="size-3" /> {formatShortDate(m.start_date)} → {formatShortDate(m.due_date)}
                  </span>
                  {m.status !== "done" && <span className={cn("font-medium", overdue ? "text-red-500" : days <= 7 ? "text-amber-600 dark:text-amber-400" : "")}>{countdown(m.due_date)}</span>}
                  <span>{m.effort_hours} h effort</span>
                  <span>{m.slack_days}d slack</span>
                  {m.depends_on.length > 0 && (
                    <span className="inline-flex items-center gap-1">
                      <GitMerge className="size-3" /> after {m.depends_on.join(", ")}
                    </span>
                  )}
                </p>
              </div>
              <StatusToggle value={m.status} label={m.title} disabled={pendingId === m.id} onChange={(s) => onStatus(m, s)} />
            </div>
            {m.description && <p className="mt-2 text-[13px] leading-relaxed text-muted-foreground">{m.description}</p>}
            {m.deliverables.length > 0 && (
              <ul className="mt-2 flex flex-wrap gap-1.5">
                {m.deliverables.map((d) => (
                  <li key={d} className="inline-flex items-center gap-1 rounded-md border bg-background px-2 py-0.5 text-xs">
                    <Package className="size-3 text-muted-foreground" /> {d}
                  </li>
                ))}
              </ul>
            )}
          </li>
        );
      })}
    </ol>
  );
}
