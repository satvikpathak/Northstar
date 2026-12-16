"use client";

/** Hook for project pages: run an agent from a button and show its trace in RunDrawer. */

import * as React from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { agentMeta } from "@/lib/agents";
import { qk } from "@/lib/queries";
import type { AgentEvent } from "@/lib/types";
import { useAgentStream, type AgentStreamState } from "@/lib/use-agent-stream";
import { RunDrawer } from "./run-drawer";

type Starter = (signal: AbortSignal) => AsyncGenerator<AgentEvent>;

/**
 * Start an agent run from a page button and show its live trace in a drawer.
 * Refreshes the project's data when the run ends.
 */
export function useRunAgent(projectId: string, opts: { onDone?: (s: AgentStreamState) => void } = {}) {
  const qc = useQueryClient();
  const [open, setOpen] = React.useState(false);
  const [meta, setMeta] = React.useState({ agent: "mentor", title: "" });
  const onDoneRef = React.useRef(opts.onDone);
  onDoneRef.current = opts.onDone;

  const stream = useAgentStream({
    onDone: (s) => {
      qc.invalidateQueries({ queryKey: ["project", String(projectId)] });
      qc.invalidateQueries({ queryKey: qk.projects });
      const name = agentMeta(meta.agent).name;
      if (s.status === "done") {
        toast.success(`${name} finished`, {
          description: s.proposals.length ? `${s.proposals.length} proposal${s.proposals.length > 1 ? "s" : ""} waiting for your approval.` : undefined,
        });
      } else if (s.status === "error" && !s.rateLimited) {
        toast.error(`${name} failed`, { description: s.error ?? undefined });
      }
      onDoneRef.current?.(s);
    },
  });

  const start = React.useCallback(
    (agent: string, title: string, starter: Starter) => {
      setMeta({ agent, title });
      setOpen(true);
      void stream.start(agent, starter);
    },
    [stream],
  );

  const runSpecialist = React.useCallback(
    (agent: "scope" | "datasets" | "planner", task: string) =>
      start(agent, task, (signal) => api.agents.run(projectId, agent, task, signal)),
    [projectId, start],
  );

  const drawer = (
    <RunDrawer
      open={open}
      onOpenChange={setOpen}
      agent={meta.agent}
      title={meta.title}
      stream={stream}
      projectId={projectId}
      onStop={stream.abort}
    />
  );

  return { start, runSpecialist, drawer, stream, isRunning: stream.isStreaming, openDrawer: () => setOpen(true) };
}

export const DEFAULT_TASKS = {
  scope: "Refine the project idea into a SMART scope with objectives, deliverables, risks and feasibility.",
  datasets: "Find suitable public datasets and the most relevant prior work for this project. Verify every link.",
  planner: "Plan milestones with dependencies and effort, fitted to the deadline, and find the critical path.",
} as const;
