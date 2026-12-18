"use client";

/**
 * The agents working on a run, as the cursors the landing page shows them as: the agent the run started with, then
 * every agent it handed work to, in order, read from the streamed trace tree. Each shows whether it is still working,
 * done or stopped, so a long report filling in has visible owners.
 */

import * as React from "react";
import { Check, ChevronRight, X } from "lucide-react";
import { agentMeta } from "@/lib/agents";
import type { RunNode } from "@/lib/trace";
import { cn } from "@/lib/utils";

type State = "working" | "done" | "stopped";
type Worker = { key: string; agent: string; state: State; depth: number; parent: string | null; parentKey: string | null };

function stateOf(node: RunNode, streaming: boolean): State {
  if (node.status === "running" || node.status === "pending") return streaming ? "working" : "stopped";
  return node.status === "done" ? "done" : "stopped";
}

/** Depth-first: the run's own agent, then each delegation in the order it happened. */
export function workersOf(root: RunNode, streaming: boolean): Worker[] {
  const out: Worker[] = [];
  const walk = (node: RunNode, path: string, depth: number, parent: string | null, parentKey: string | null) => {
    out.push({ key: path, agent: node.agent, state: stateOf(node, streaming), depth, parent, parentKey });
    node.items.forEach((item) => {
      if (item.kind === "delegate" && item.child) walk(item.child, `${path}/${item.id}`, depth + 1, node.agent, path);
    });
  };
  walk(root, "root", 0, null, null);
  return out;
}

export function Cursor({ color, className }: { color: string; className?: string }) {
  return (
    <svg viewBox="0 0 18 20" aria-hidden className={cn("size-3.5 shrink-0", className)}>
      <path d="M2 1.5 L2 16.5 L6.2 12.6 L9.2 18.8 L11.9 17.5 L8.9 11.4 L14.6 11.2 Z" fill={color} stroke="var(--background)" strokeWidth="1.4" strokeLinejoin="round" />
    </svg>
  );
}

export function AgentsAtWork({ root, streaming, className }: { root: RunNode | null; streaming: boolean; className?: string }) {
  if (!root) return null;
  const workers = workersOf(root, streaming);
  return (
    // One row that scrolls sideways: new agents never push the trace down or crowd a narrow drawer.
    <ol
      className={cn("flex h-7 items-center gap-x-1 overflow-x-auto overflow-y-hidden [scrollbar-width:none] [&::-webkit-scrollbar]:hidden", className)}
      aria-label="Agents in this run"
    >
      {workers.map((w, i) => {
        const m = agentMeta(w.agent);
        return (
          <li key={w.key} className="motion-enter flex shrink-0 items-center gap-1" style={{ "--i": i } as React.CSSProperties}>
            {/* Right after the agent that handed it the work: a chevron. Anywhere else: a dot and the delegating
                agent's name, so the row never suggests a hand-off that did not happen. */}
            {i > 0 &&
              (workers[i - 1].key === w.parentKey ? (
                <ChevronRight className="size-3 text-muted-foreground/70" aria-hidden />
              ) : (
                <span className="flex items-center gap-0.5 pl-1 text-[10px] whitespace-nowrap text-muted-foreground" aria-hidden>
                  <span className="pr-1 text-muted-foreground/50">·</span>
                  {w.parent && agentMeta(w.parent).name}
                  <ChevronRight className="size-3 text-muted-foreground/70" />
                </span>
              ))}
            <span
              className={cn(
                "inline-flex h-6 items-center gap-1.5 rounded-full border px-2 text-[11px] font-medium transition-colors duration-300",
                w.state === "working" ? "border-current/30 bg-card shadow-sm" : "border-transparent bg-muted/70",
              )}
              style={{ color: m.hex }}
            >
              <Cursor color={m.hex} className={cn(w.state === "working" && "agent-cursor-working")} />
              <span className="text-foreground">{m.name}</span>
              {w.parent && <span className="sr-only">, from {agentMeta(w.parent).name}</span>}
              {w.state === "working" ? (
                <span className="flex gap-0.5" aria-hidden>
                  <span className="size-1 animate-pulse rounded-full bg-current motion-reduce:animate-none" />
                  <span className="size-1 animate-pulse rounded-full bg-current [animation-delay:150ms] motion-reduce:animate-none" />
                  <span className="size-1 animate-pulse rounded-full bg-current [animation-delay:300ms] motion-reduce:animate-none" />
                </span>
              ) : w.state === "done" ? (
                <Check className="size-3 text-emerald-600 dark:text-emerald-400" strokeWidth={3} aria-hidden />
              ) : (
                <X className="size-3 text-muted-foreground" strokeWidth={3} aria-hidden />
              )}
              <span className="sr-only">: {w.state}</span>
            </span>
          </li>
        );
      })}
    </ol>
  );
}
