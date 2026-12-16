/**
 * Live and persisted agent traces share one tree model:
 * a RunNode holds ordered items; delegations nest a child RunNode.
 *
 * SSE events carry no run id (see docs/ARCHITECTURE.md), so events are attributed with a stack:
 * `delegate` opens a child (keyed by child_run_id), the child's `run_finished` closes it.
 */
import type { AgentEvent, AgentRun, AgentStep, RunStatus } from "./types";
import { parseTimestamp } from "./utils";

export type TraceItem =
  | { kind: "thinking"; id: string; text: string }
  | { kind: "text"; id: string; text: string }
  | {
      kind: "tool";
      id: string;
      stepId: string;
      tool: string;
      input: Record<string, unknown>;
      startedAt: number;
      result?: { ok: boolean; summary: string; output?: unknown; latencyMs: number | null };
    }
  | { kind: "delegate"; id: string; toAgent: string; task: string; childRunId: number | null; child: RunNode | null }
  | { kind: "proposal"; id: string; proposalId: number; proposalKind: "scope" | "plan"; title: string }
  | { kind: "error"; id: string; message: string };

export interface Usage {
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
}

export interface RunNode {
  runId: number | null;
  agent: string;
  model: string;
  status: RunStatus | "pending";
  items: TraceItem[];
  usage: Usage | null;
  finalText: string;
  startedAt: number;
  finishedAt: number | null;
}

export function emptyRun(agent: string): RunNode {
  return { runId: null, agent, model: "", status: "pending", items: [], usage: null, finalText: "", startedAt: Date.now(), finishedAt: null };
}

let uid = 0;
const nid = () => `t${++uid}`;

/** Mutable reducer state for a streaming run tree. */
export class TraceBuilder {
  root: RunNode;
  private stack: RunNode[];

  constructor(agent: string) {
    this.root = emptyRun(agent);
    this.stack = [this.root];
  }

  private get current(): RunNode {
    return this.stack[this.stack.length - 1];
  }

  apply(ev: AgentEvent): void {
    const cur = this.current;
    switch (ev.type) {
      case "run_started": {
        // The root's own start, or a delegated child announcing itself.
        if (cur.runId === null || cur.runId === ev.data.run_id) {
          cur.runId = ev.data.run_id;
          cur.agent = ev.data.agent || cur.agent;
          cur.model = ev.data.model;
          cur.status = "running";
        } else {
          const child = this.openChild(ev.data.agent, ev.data.run_id);
          child.model = ev.data.model;
        }
        break;
      }
      case "thinking": {
        const last = cur.items[cur.items.length - 1];
        if (last?.kind === "thinking") last.text += (last.text ? "\n\n" : "") + ev.data.text;
        else cur.items.push({ kind: "thinking", id: nid(), text: ev.data.text });
        break;
      }
      case "text": {
        const last = cur.items[cur.items.length - 1];
        if (last?.kind === "text") last.text += ev.data.delta;
        else cur.items.push({ kind: "text", id: nid(), text: ev.data.delta });
        break;
      }
      case "tool_call":
        cur.items.push({ kind: "tool", id: nid(), stepId: String(ev.data.step_id), tool: ev.data.tool, input: ev.data.input ?? {}, startedAt: Date.now() });
        break;
      case "tool_result": {
        const call = findTool(cur, String(ev.data.step_id), ev.data.tool);
        const result = {
          ok: ev.data.ok,
          summary: ev.data.summary,
          output: ev.data.output,
          latencyMs: ev.data.latency_ms ?? (call ? Date.now() - call.startedAt : null),
        };
        if (call) call.result = result;
        else cur.items.push({ kind: "tool", id: nid(), stepId: String(ev.data.step_id), tool: ev.data.tool, input: {}, startedAt: Date.now(), result });
        break;
      }
      case "delegate": {
        // Some servers announce the child (run_started) before the parent's delegate event.
        if (this.stack.length > 1 && cur.runId !== null && cur.runId === ev.data.child_run_id) {
          const parent = this.stack[this.stack.length - 2];
          const item = parent.items.find((i) => i.kind === "delegate" && i.child === cur);
          if (item && item.kind === "delegate") {
            item.task = ev.data.task;
            item.toAgent = ev.data.to_agent || item.toAgent;
          }
          break;
        }
        this.openChild(ev.data.to_agent, ev.data.child_run_id ?? null, ev.data.task);
        break;
      }
      case "proposal":
        cur.items.push({ kind: "proposal", id: nid(), proposalId: ev.data.proposal_id, proposalKind: ev.data.kind, title: ev.data.title });
        break;
      case "usage":
        cur.usage = {
          input_tokens: (cur.usage?.input_tokens ?? 0) + (ev.data.input_tokens ?? 0),
          output_tokens: (cur.usage?.output_tokens ?? 0) + (ev.data.output_tokens ?? 0),
          cost_usd: (cur.usage?.cost_usd ?? 0) + (ev.data.cost_usd ?? 0),
        };
        break;
      case "run_finished": {
        // Close the node this event belongs to (match by id when we can).
        let idx = this.stack.length - 1;
        for (let i = this.stack.length - 1; i >= 0; i--) {
          if (this.stack[i].runId === ev.data.run_id) {
            idx = i;
            break;
          }
        }
        const node = this.stack[idx];
        node.status = ev.data.status;
        node.finishedAt = Date.now();
        if (ev.data.final_text) node.finalText = ev.data.final_text;
        if (idx > 0) this.stack.splice(idx);
        break;
      }
      case "error":
        cur.items.push({ kind: "error", id: nid(), message: ev.data.message });
        break;
    }
  }

  private openChild(agent: string, runId: number | null, task = ""): RunNode {
    const parent = this.current;
    // A delegate event already opened this child; the child's run_started just fills it in.
    const existing = parent.items.find(
      (i): i is Extract<TraceItem, { kind: "delegate" }> => i.kind === "delegate" && i.child !== null && i.child.status === "pending" && (runId === null || i.childRunId === runId || i.childRunId === null),
    );
    if (existing?.child) {
      existing.child.runId = runId ?? existing.child.runId;
      existing.child.status = "running";
      existing.child.agent = agent || existing.child.agent;
      existing.childRunId = runId ?? existing.childRunId;
      if (!this.stack.includes(existing.child)) this.stack.push(existing.child);
      return existing.child;
    }
    const child = emptyRun(agent);
    child.runId = runId;
    parent.items.push({ kind: "delegate", id: nid(), toAgent: agent, task, childRunId: runId, child });
    this.stack.push(child);
    return child;
  }

  /** Mark any still-open nodes as failed (stream ended early or was aborted). */
  close(status: RunStatus = "failed"): void {
    for (const node of this.stack) {
      if (node.status === "running" || node.status === "pending") {
        node.status = status;
        node.finishedAt = Date.now();
      }
    }
    this.stack = [this.root];
  }

  /** Total usage across the whole tree. */
  totalUsage(): Usage {
    const sum: Usage = { input_tokens: 0, output_tokens: 0, cost_usd: 0 };
    const walk = (n: RunNode) => {
      if (n.usage) {
        sum.input_tokens += n.usage.input_tokens;
        sum.output_tokens += n.usage.output_tokens;
        sum.cost_usd += n.usage.cost_usd;
      }
      for (const i of n.items) if (i.kind === "delegate" && i.child) walk(i.child);
    };
    walk(this.root);
    return sum;
  }
}

function findTool(node: RunNode, stepId: string, tool: string) {
  const open = node.items.filter((i): i is Extract<TraceItem, { kind: "tool" }> => i.kind === "tool" && !i.result);
  if (stepId) {
    const exact = open.find((i) => i.stepId === stepId);
    if (exact) return exact;
  }
  // No usable id: pair with the oldest unanswered call to the same tool.
  return open.find((i) => i.tool === tool);
}

/** Build a RunNode from a persisted run + its steps (GET /runs/{id}). */
export function runFromSteps(run: AgentRun, steps: AgentStep[]): RunNode {
  const node: RunNode = {
    runId: run.id,
    agent: run.agent,
    model: run.model,
    status: run.status,
    items: [],
    usage: { input_tokens: run.input_tokens, output_tokens: run.output_tokens, cost_usd: run.cost_usd },
    finalText: run.final_text,
    startedAt: parseTimestamp(run.started_at).getTime(),
    finishedAt: run.finished_at ? parseTimestamp(run.finished_at).getTime() : null,
  };
  const str = (v: unknown) => (typeof v === "string" ? v : v == null ? "" : JSON.stringify(v));
  for (const s of [...steps].sort((a, b) => a.idx - b.idx)) {
    const p = s.payload ?? {};
    const id = `s${s.id}`;
    switch (s.type) {
      case "thinking":
        node.items.push({ kind: "thinking", id, text: str(p.text) });
        break;
      case "text":
        node.items.push({ kind: "text", id, text: str(p.text ?? p.delta) });
        break;
      case "tool_call":
        node.items.push({
          kind: "tool",
          id,
          stepId: str(p.step_id ?? s.id),
          tool: s.tool ?? str(p.tool),
          input: (p.input as Record<string, unknown>) ?? {},
          startedAt: parseTimestamp(s.created_at).getTime(),
        });
        break;
      case "tool_result": {
        const stepId = str(p.step_id ?? "");
        const call = findTool(node, stepId, s.tool ?? str(p.tool));
        const result = { ok: p.ok !== false, summary: str(p.summary), output: p.output, latencyMs: s.latency_ms };
        if (call) call.result = result;
        else node.items.push({ kind: "tool", id, stepId, tool: s.tool ?? str(p.tool), input: {}, startedAt: 0, result });
        break;
      }
      case "delegate":
        node.items.push({
          kind: "delegate",
          id,
          toAgent: str(p.to_agent),
          task: str(p.task),
          childRunId: typeof p.child_run_id === "number" ? p.child_run_id : null,
          child: null,
        });
        break;
      case "proposal":
        node.items.push({
          kind: "proposal",
          id,
          proposalId: Number(p.proposal_id),
          proposalKind: (p.kind as "scope" | "plan") ?? "scope",
          title: str(p.title),
        });
        break;
      case "error":
        node.items.push({ kind: "error", id, message: str(p.message ?? p.error) });
        break;
    }
  }
  return node;
}

/** Shallow-ish deep clone so React sees a new tree after each mutation. */
export function snapshot(node: RunNode): RunNode {
  return {
    ...node,
    usage: node.usage ? { ...node.usage } : null,
    items: node.items.map((i) => {
      if (i.kind === "delegate") return { ...i, child: i.child ? snapshot(i.child) : null };
      if (i.kind === "tool") return { ...i, result: i.result ? { ...i.result } : undefined };
      return { ...i };
    }),
  };
}
