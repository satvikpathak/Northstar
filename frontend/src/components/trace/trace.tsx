"use client";

/** Renders an agent run's trace tree: thinking, tool calls, nested delegations, proposals and text. */

import * as React from "react";
import Link from "next/link";
import { AlertTriangle, ArrowRightLeft, Brain, Check, ChevronRight, CornerDownRight, ExternalLink, LoaderCircle, Wrench, X } from "lucide-react";
import { AgentAvatar } from "@/components/agent-badge";
import { Markdown } from "@/components/markdown";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { agentMeta } from "@/lib/agents";
import type { RunNode, TraceItem } from "@/lib/trace";
import { cn, formatDuration } from "@/lib/utils";
import { ProposalCard } from "./proposal-card";
import { UsageMeter } from "./usage-meter";

function keyInput(input: Record<string, unknown>): string {
  const entries = Object.entries(input ?? {}).filter(([, v]) => v !== null && v !== undefined && v !== "");
  if (!entries.length) return "";
  return entries
    .slice(0, 2)
    .map(([k, v]) => {
      const s = typeof v === "string" ? v : JSON.stringify(v);
      return `${k}: ${s.length > 60 ? `${s.slice(0, 57)}…` : s}`;
    })
    .join("  ·  ");
}

function Json({ value }: { value: unknown }) {
  if (value === undefined || value === null) return null;
  return (
    <pre className="max-h-64 overflow-auto rounded-md bg-muted/60 p-2 font-mono text-[11px] leading-relaxed whitespace-pre-wrap scrollbar-thin">
      {typeof value === "string" ? value : JSON.stringify(value, null, 2)}
    </pre>
  );
}

function Thinking({ text, defaultOpen }: { text: string; defaultOpen?: boolean }) {
  const [open, setOpen] = React.useState(!!defaultOpen);
  return (
    <Collapsible open={open} onOpenChange={setOpen}>
      <CollapsibleTrigger className="group flex w-full items-start gap-2 rounded-md py-0.5 text-left text-xs text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring">
        <Brain className="mt-0.5 size-3.5 shrink-0" />
        <span className={cn("min-w-0 flex-1 italic", !open && "line-clamp-1")}>{open ? "Thinking" : text}</span>
        <ChevronRight className="mt-0.5 size-3.5 shrink-0 transition-transform group-data-[state=open]:rotate-90" />
      </CollapsibleTrigger>
      <CollapsibleContent>
        <p className="mt-1 ml-5.5 border-l-2 pl-3 text-xs leading-relaxed whitespace-pre-wrap text-muted-foreground italic">{text}</p>
      </CollapsibleContent>
    </Collapsible>
  );
}

function ToolCard({ item }: { item: Extract<TraceItem, { kind: "tool" }> }) {
  const [open, setOpen] = React.useState(false);
  const r = item.result;
  const summary = keyInput(item.input);
  return (
    <Collapsible open={open} onOpenChange={setOpen} className={cn("rounded-lg border bg-card/60 text-xs", r && !r.ok && "border-red-500/40 bg-red-500/5")}>
      <CollapsibleTrigger className="group flex w-full items-center gap-2 px-2.5 py-2 text-left outline-none focus-visible:ring-2 focus-visible:ring-ring rounded-lg">
        <span className={cn("grid size-5 shrink-0 place-items-center rounded", !r ? "text-sky-500" : r.ok ? "bg-emerald-500/12 text-emerald-600 dark:text-emerald-400" : "bg-red-500/12 text-red-600")}>
          {!r ? <LoaderCircle className="size-3.5 animate-spin" /> : r.ok ? <Check className="size-3" strokeWidth={3} /> : <X className="size-3" strokeWidth={3} />}
        </span>
        <Wrench className="size-3 shrink-0 text-muted-foreground" />
        <span className="font-mono font-medium">{item.tool}</span>
        {summary && <span className="hidden min-w-0 flex-1 truncate font-mono text-muted-foreground sm:block">{summary}</span>}
        <span className="ml-auto shrink-0 font-mono text-[10px] text-muted-foreground tabular-nums">{r ? formatDuration(r.latencyMs) : "running"}</span>
        <ChevronRight className="size-3.5 shrink-0 text-muted-foreground transition-transform group-data-[state=open]:rotate-90" />
      </CollapsibleTrigger>
      {r?.summary && (
        <p className={cn("-mt-1 px-2.5 pb-2 pl-9 text-muted-foreground", !r.ok && "text-red-600 dark:text-red-400")}>{r.summary}</p>
      )}
      <CollapsibleContent className="grid gap-2 border-t px-2.5 py-2">
        <div>
          <p className="mb-1 text-[10px] font-medium text-muted-foreground uppercase">Input</p>
          <Json value={item.input} />
        </div>
        {r?.output !== undefined && r?.output !== null && (
          <div>
            <p className="mb-1 text-[10px] font-medium text-muted-foreground uppercase">Output</p>
            <Json value={r.output} />
          </div>
        )}
      </CollapsibleContent>
    </Collapsible>
  );
}

function Delegation({
  item,
  projectId,
  streaming,
  renderChild,
}: {
  item: Extract<TraceItem, { kind: "delegate" }>;
  projectId?: string;
  streaming?: boolean;
  renderChild?: (runId: number) => React.ReactNode;
}) {
  const m = agentMeta(item.toAgent);
  const child = item.child;
  const lazy = !child && item.childRunId != null && !!renderChild;
  const [open, setOpen] = React.useState(!lazy);
  const running = child && (child.status === "running" || child.status === "pending");
  return (
    <div className={cn("rounded-lg border-l-2 pl-3", m.border)}>
      <Collapsible open={open} onOpenChange={setOpen}>
        <div className="flex items-center gap-2">
          <CollapsibleTrigger className="group flex min-w-0 flex-1 items-center gap-2 rounded-md py-1 text-left text-xs outline-none focus-visible:ring-2 focus-visible:ring-ring">
            <CornerDownRight className="size-3.5 shrink-0 text-muted-foreground" />
            <AgentAvatar agent={item.toAgent} className="size-5 rounded-md [&_svg]:size-3" />
            <span className="min-w-0 truncate">
              Delegated to <span className={cn("font-semibold", m.text)}>{m.name}</span>
              {item.task && <span className="text-muted-foreground"> · {item.task}</span>}
            </span>
            {running && <LoaderCircle className={cn("size-3.5 shrink-0 animate-spin", m.text)} />}
            {(child || lazy) && <ChevronRight className="size-3.5 shrink-0 text-muted-foreground transition-transform group-data-[state=open]:rotate-90" />}
          </CollapsibleTrigger>
          {item.childRunId && (
            <Link prefetch={false} href={`/runs/${item.childRunId}`} className="shrink-0 rounded p-1 text-muted-foreground hover:text-foreground" aria-label="Open the delegated agent's steps">
              <ExternalLink className="size-3.5" />
            </Link>
          )}
        </div>
        {child && (
          <CollapsibleContent className={cn("mt-1 rounded-lg p-2.5", m.bg)}>
            <Trace node={child} projectId={projectId} streaming={streaming && !!running} nested renderChild={renderChild} />
          </CollapsibleContent>
        )}
        {lazy && item.childRunId != null && (
          <CollapsibleContent className={cn("mt-1 rounded-lg p-2.5", m.bg)}>{renderChild?.(item.childRunId)}</CollapsibleContent>
        )}
      </Collapsible>
    </div>
  );
}

/** Renders a run's trace: thinking, tool calls, delegations (nested), proposals and text. */
export function Trace({
  node,
  projectId,
  streaming,
  nested,
  hideText,
  thinkingOpen,
  renderChild,
}: {
  node: RunNode;
  projectId?: string;
  streaming?: boolean;
  nested?: boolean;
  hideText?: boolean;
  thinkingOpen?: boolean;
  /** Render a delegated child run that was not streamed (e.g. lazily loaded from /runs/{id}). */
  renderChild?: (runId: number) => React.ReactNode;
}) {
  const lastTextId = [...node.items].reverse().find((i) => i.kind === "text")?.id;
  const items = hideText ? node.items.filter((i) => i.kind !== "text") : node.items;
  return (
    // While a run streams, each new step rises in as it arrives (the animation runs once, when the step mounts).
    <div className={cn("grid gap-2", streaming && "[&>*]:motion-enter")}>
      {items.map((item) => {
        switch (item.kind) {
          case "thinking":
            return <Thinking key={item.id} text={item.text} defaultOpen={thinkingOpen} />;
          case "text":
            return (
              <Markdown key={item.id} className={cn(nested && "text-[13px]", streaming && item.id === lastTextId && "[&>*:last-child]:streaming-caret")}>
                {item.text}
              </Markdown>
            );
          case "tool":
            return <ToolCard key={item.id} item={item} />;
          case "delegate":
            return <Delegation key={item.id} item={item} projectId={projectId} streaming={streaming} renderChild={renderChild} />;
          case "proposal":
            return projectId ? (
              <ProposalCard key={item.id} projectId={projectId} proposalId={item.proposalId} kind={item.proposalKind} title={item.title} />
            ) : (
              <div key={item.id} className="rounded-lg border p-2.5 text-xs">
                {item.proposalKind} proposal #{item.proposalId}: {item.title}
              </div>
            );
          case "fallback":
            return (
              <div key={item.id} className="flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/5 px-2.5 py-2 text-xs text-amber-800 dark:text-amber-300">
                <ArrowRightLeft className="mt-px size-3.5 shrink-0" />
                <span>
                  {item.sticky ? "Continued on " : "Switched to "}
                  <span className="font-mono">{item.toModel || "a fallback model"}</span>
                  {item.fromModel && (
                    <>
                      {" "}from <span className="font-mono">{item.fromModel}</span>
                    </>
                  )}
                  {item.sticky ? " after an earlier refusal fallback." : ` because the model declined${item.category ? ` (${item.category})` : ""}.`}
                </span>
              </div>
            );
          case "error":
            return (
              <div key={item.id} role="alert" className="flex items-start gap-2 rounded-lg border border-red-500/30 bg-red-500/5 px-2.5 py-2 text-xs text-red-700 dark:text-red-400">
                <AlertTriangle className="mt-px size-3.5 shrink-0" />
                {item.message}
              </div>
            );
        }
      })}
      {streaming && node.items.length === 0 && (
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <LoaderCircle className="size-3.5 animate-spin" /> Starting {agentMeta(node.agent).name}…
        </div>
      )}
      {nested && node.usage && !streaming && <UsageMeter usage={node.usage} className="mt-1" />}
    </div>
  );
}
