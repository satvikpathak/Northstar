/** Health, project status and run status badges, plus the shared health colours. */

import { CircleAlert, CircleCheck, CircleDashed, CircleX } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { Health, ProjectStatus, RunStatus } from "@/lib/types";
import { titleCase } from "@/lib/utils";

const HEALTH = {
  on_track: { label: "On track", variant: "success", icon: CircleCheck },
  at_risk: { label: "At risk", variant: "warning", icon: CircleAlert },
  behind: { label: "Behind", variant: "danger", icon: CircleX },
  unknown: { label: "No check-in yet", variant: "secondary", icon: CircleDashed },
} as const;

export const HEALTH_COLORS: Record<Health, string> = {
  on_track: "#3f8f66",
  at_risk: "#c4923a",
  behind: "#c4524a",
  unknown: "#9a9a9a",
};

export function healthLabel(h: Health | string): string {
  return HEALTH[h as Health]?.label ?? titleCase(String(h));
}

export function HealthBadge({ health, className }: { health: Health | string; className?: string }) {
  const h = HEALTH[health as Health] ?? HEALTH.unknown;
  const Icon = h.icon;
  return (
    <Badge variant={h.variant} className={className}>
      <Icon /> {h.label}
    </Badge>
  );
}

const STATUS_LABEL: Record<ProjectStatus, string> = {
  ideation: "Ideation",
  scoped: "Scoped",
  planned: "Planned",
  in_progress: "In progress",
  completed: "Completed",
};

export function StatusBadge({ status }: { status: ProjectStatus | string }) {
  return (
    <Badge variant="outline" className="font-normal">
      {STATUS_LABEL[status as ProjectStatus] ?? titleCase(String(status))}
    </Badge>
  );
}

export function RunStatusBadge({ status }: { status: RunStatus | string }) {
  const map: Record<string, { v: "success" | "danger" | "warning" | "info" | "secondary"; l: string }> = {
    done: { v: "success", l: "Done" },
    failed: { v: "danger", l: "Failed" },
    refused: { v: "warning", l: "Refused" },
    step_limit: { v: "warning", l: "Step limit" },
    running: { v: "info", l: "Running" },
  };
  const s = map[status] ?? { v: "secondary" as const, l: titleCase(String(status)) };
  return (
    <Badge variant={s.v}>
      {status === "running" && <span className="size-1.5 animate-pulse rounded-full bg-current" />}
      {s.l}
    </Badge>
  );
}
