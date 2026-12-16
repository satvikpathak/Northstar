import { Bot, CalendarRange, ClipboardCheck, Database, Target, type LucideIcon } from "lucide-react";

export interface AgentMeta {
  key: string;
  name: string;
  role: string;
  icon: LucideIcon;
  /** Tailwind classes; kept as full literals so they survive purging. */
  text: string;
  bg: string;
  border: string;
  dot: string;
  hex: string;
}

export const AGENTS: Record<string, AgentMeta> = {
  mentor: {
    key: "mentor",
    name: "Mentor",
    role: "Orchestrator. Answers questions and delegates to specialists.",
    icon: Bot,
    text: "text-violet-600 dark:text-violet-400",
    bg: "bg-violet-500/10",
    border: "border-violet-500/30",
    dot: "bg-violet-500",
    hex: "#8b5cf6",
  },
  scope: {
    key: "scope",
    name: "Scope Refiner",
    role: "Turns a rough idea into a SMART, feasible scope with risks.",
    icon: Target,
    text: "text-sky-600 dark:text-sky-400",
    bg: "bg-sky-500/10",
    border: "border-sky-500/30",
    dot: "bg-sky-500",
    hex: "#0ea5e9",
  },
  datasets: {
    key: "datasets",
    name: "Dataset Scout",
    role: "Finds real datasets and papers, verifies every link, ranks by fit.",
    icon: Database,
    text: "text-emerald-600 dark:text-emerald-400",
    bg: "bg-emerald-500/10",
    border: "border-emerald-500/30",
    dot: "bg-emerald-500",
    hex: "#10b981",
  },
  planner: {
    key: "planner",
    name: "Milestone Planner",
    role: "Builds milestones with dependencies and fits them to the deadline.",
    icon: CalendarRange,
    text: "text-amber-600 dark:text-amber-400",
    bg: "bg-amber-500/10",
    border: "border-amber-500/30",
    dot: "bg-amber-500",
    hex: "#f59e0b",
  },
  reviewer: {
    key: "reviewer",
    name: "Progress Reviewer",
    role: "Reviews submissions against the checklist with quoted evidence.",
    icon: ClipboardCheck,
    text: "text-rose-600 dark:text-rose-400",
    bg: "bg-rose-500/10",
    border: "border-rose-500/30",
    dot: "bg-rose-500",
    hex: "#f43f5e",
  },
};

export const AGENT_ORDER = ["mentor", "scope", "datasets", "planner", "reviewer"] as const;

export function agentMeta(key: string | null | undefined): AgentMeta {
  return (
    AGENTS[key ?? ""] ?? {
      ...AGENTS.mentor,
      key: key ?? "agent",
      name: key ? key.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()) : "Agent",
      text: "text-muted-foreground",
      bg: "bg-muted",
      border: "border-border",
      dot: "bg-muted-foreground",
      hex: "#71717a",
    }
  );
}
