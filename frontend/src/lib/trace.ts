/**
 * Live and persisted agent traces share one tree model:
 * a RunNode holds ordered items; delegations nest a child RunNode.
 *
 * The backend tags every SSE event with `run_id` and `agent`, so an event goes to the node with that run id.
 * Events without a known run id fall back to a stack: `delegate` opens a child (keyed by child_run_id),
 * the child's `run_finished` closes it.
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
  | { kind: "error"; id: string; message: string }
  | { kind: "fallback"; id: string; fromModel: string; toModel: string; category: string | null; sticky: boolean };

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

  /** The node with this run id anywhere in the tree. */
  private find(runId: number | null | undefined, node: RunNode = this.root): RunNode | null {
    if (runId == null) return null;
    if (node.runId === runId) return node;
    for (const i of node.items) {
      if (i.kind === "delegate" && i.child) {
        const hit = this.find(runId, i.child);
        if (hit) return hit;
      }
    }
    return null;
  }

  apply(ev: AgentEvent): void {
    if (ev.type === "recorded") return; // the banner of a replayed run, not part of the trace tree
    const tagged = ev.type === "run_started" ? null : this.find(ev.data.run_id);
    const cur = tagged ?? this.current;
    switch (ev.type) {
      case "run_started": {
        const known = this.find(ev.data.run_id);
        if (known) {
          // A delegate event already opened this child: fill it in.
          known.agent = ev.data.agent || known.agent;
          known.model = ev.data.model;
          known.status = "running";
          if (!this.stack.includes(known)) this.stack.push(known);
          break;
        }
        const top = this.current;
        // The root's own start, or a delegated child announcing itself.
        if (top === this.root && top.runId === null) {
          top.runId = ev.data.run_id;
          top.agent = ev.data.agent || top.agent;
          top.model = ev.data.model;
          top.status = "running";
        } else {
          const parent = this.find(ev.data.parent_run_id) ?? top;
          const child = this.openChild(ev.data.agent, ev.data.run_id, "", parent);
          child.model = ev.data.model;
        }
        break;
      }
      case "thinking": {
        const last = cur.items[cur.items.length - 1];
        // Thinking streams as deltas (fragments of one summary), so join them as they come.
        if (last?.kind === "thinking") last.text += ev.data.text;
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
        const existing = this.find(ev.data.child_run_id);
        if (existing && existing !== this.root) {
          const owner = this.ownerOf(existing);
          const item = owner?.items.find((i) => i.kind === "delegate" && i.child === existing);
          if (item && item.kind === "delegate") {
            item.task = ev.data.task;
            item.toAgent = ev.data.to_agent || item.toAgent;
          }
          break;
        }
        this.openChild(ev.data.to_agent, ev.data.child_run_id ?? null, ev.data.task, cur);
        break;
      }
      case "proposal":
        cur.items.push({ kind: "proposal", id: nid(), proposalId: ev.data.proposal_id, proposalKind: ev.data.kind, title: ev.data.title });
        break;
      case "usage":
        // Each usage event carries the run's running total so far, not this turn's share: replace, never add.
        cur.usage = {
          input_tokens: ev.data.input_tokens ?? 0,
          output_tokens: ev.data.output_tokens ?? 0,
          cost_usd: ev.data.cost_usd ?? 0,
        };
        break;
      case "run_finished": {
        // Close the node this event belongs to (match by id when we can).
        const node = tagged ?? this.current;
        node.status = ev.data.status;
        node.finishedAt = Date.now();
        if (ev.data.final_text) node.finalText = ev.data.final_text;
        const idx = this.stack.indexOf(node);
        if (idx > 0) this.stack.splice(idx);
        break;
      }
      case "error":
        cur.items.push({ kind: "error", id: nid(), message: ev.data.message });
        break;
      case "fallback":
        cur.items.push({ kind: "fallback", id: nid(), fromModel: ev.data.from_model, toModel: ev.data.to_model, category: ev.data.category ?? null, sticky: !!ev.data.sticky });
        if (ev.data.to_model) cur.model = ev.data.to_model;
        break;
    }
  }

  /** The node whose delegate item holds this child. */
  private ownerOf(child: RunNode, node: RunNode = this.root): RunNode | null {
    for (const i of node.items) {
      if (i.kind !== "delegate" || !i.child) continue;
      if (i.child === child) return node;
      const hit = this.ownerOf(child, i.child);
      if (hit) return hit;
    }
    return null;
  }

  private openChild(agent: string, runId: number | null, task = "", parent: RunNode = this.current): RunNode {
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
        // The backend stores the matching tool_call step id as `call_step_id`.
        const stepId = str(p.step_id ?? p.call_step_id ?? "");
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
      case "fallback":
        node.items.push({
          kind: "fallback",
          id,
          fromModel: str(p.from_model),
          toModel: str(p.to_model),
          category: typeof p.category === "string" ? p.category : null,
          sticky: p.sticky === true,
        });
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

/** True when this message is already shown as an error item somewhere in the trace (avoids a duplicate banner). */
export function traceShowsError(node: RunNode | null, message: string | null): boolean {
  if (!node || !message) return false;
  return node.items.some((i) => (i.kind === "error" && i.message === message) || (i.kind === "delegate" && traceShowsError(i.child, message)));
}
