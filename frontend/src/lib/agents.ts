/** Agent registry for the UI: name, icon and colours of each agent, and their display order. */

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
    text: "text-[#4d4d4d] dark:text-[#c9c9c9]",
    bg: "bg-[#4d4d4d]/10 dark:bg-[#c9c9c9]/10",
    border: "border-[#4d4d4d]/30 dark:border-[#c9c9c9]/30",
    dot: "bg-[#4d4d4d] dark:bg-[#c9c9c9]",
    hex: "#4d4d4d",
  },
  scope: {
    key: "scope",
    name: "Scope Refiner",
    role: "Turns a rough idea into a SMART, feasible scope with risks.",
    icon: Target,
    text: "text-[#456f89] dark:text-[#9cc0d6]",
    bg: "bg-[#456f89]/10 dark:bg-[#9cc0d6]/10",
    border: "border-[#456f89]/30 dark:border-[#9cc0d6]/30",
    dot: "bg-[#456f89] dark:bg-[#9cc0d6]",
    hex: "#456f89",
  },
  datasets: {
    key: "datasets",
    name: "Dataset Scout",
    role: "Finds real datasets and papers, verifies every link, ranks by fit.",
    icon: Database,
    text: "text-[#3f7459] dark:text-[#9ccbb2]",
    bg: "bg-[#3f7459]/10 dark:bg-[#9ccbb2]/10",
    border: "border-[#3f7459]/30 dark:border-[#9ccbb2]/30",
    dot: "bg-[#3f7459] dark:bg-[#9ccbb2]",
    hex: "#3f7459",
  },
  planner: {
    key: "planner",
    name: "Milestone Planner",
    role: "Builds milestones with dependencies and fits them to the deadline.",
    icon: CalendarRange,
    text: "text-[#85621f] dark:text-[#d8b878]",
    bg: "bg-[#85621f]/10 dark:bg-[#d8b878]/10",
    border: "border-[#85621f]/30 dark:border-[#d8b878]/30",
    dot: "bg-[#85621f] dark:bg-[#d8b878]",
    hex: "#85621f",
  },
  reviewer: {
    key: "reviewer",
    name: "Progress Reviewer",
    role: "Reviews submissions against the checklist with quoted evidence.",
    icon: ClipboardCheck,
    text: "text-[#a35a68] dark:text-[#d9a1ab]",
    bg: "bg-[#a35a68]/10 dark:bg-[#d9a1ab]/10",
    border: "border-[#a35a68]/30 dark:border-[#d9a1ab]/30",
    dot: "bg-[#a35a68] dark:bg-[#d9a1ab]",
    hex: "#a35a68",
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
      hex: "#8a8a8a",
    }
  );
}
