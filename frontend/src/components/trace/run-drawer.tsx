"use client";

/** Side drawer with the live trace of an agent run started by useRunAgent. */

import Link from "next/link";
import { ExternalLink, Square } from "lucide-react";
import { AgentAvatar } from "@/components/agent-badge";
import { RunStatusBadge } from "@/components/health";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { agentMeta } from "@/lib/agents";
import type { AgentStreamState } from "@/lib/use-agent-stream";
import { AgentsAtWork } from "./agents-at-work";
import { Trace } from "./trace";
import { traceShowsError } from "@/lib/trace";
import { RecordedBanner } from "./recorded-banner";
import { UsageMeter } from "./usage-meter";

/** Side drawer that shows a live agent run started from a page action. */
export function RunDrawer({
  open,
  onOpenChange,
  agent,
  title,
  stream,
  projectId,
  onStop,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  agent: string;
  title: string;
  stream: AgentStreamState;
  projectId: string;
  onStop: () => void;
}) {
  const m = agentMeta(agent);
  const streaming = stream.status === "streaming";
  const root = stream.root;
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent className="sm:max-w-xl">
        <SheetHeader>
          <div className="flex items-center gap-2.5">
            <AgentAvatar agent={agent} />
            <div className="min-w-0">
              <SheetTitle>{m.name}</SheetTitle>
              <SheetDescription className="truncate">{title}</SheetDescription>
            </div>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <RunStatusBadge status={streaming ? "running" : stream.status === "error" ? "failed" : stream.status === "aborted" ? "failed" : (root?.status ?? "done")} />
            {root?.model && <span className="font-mono text-[11px] text-muted-foreground">{root.model}</span>}
            {root?.runId != null && root.runId > 0 && (
              <Link prefetch={false} href={`/runs/${root.runId}`} className="inline-flex items-center gap-1 text-[11px] text-muted-foreground hover:text-foreground">
                Every step <ExternalLink className="size-3" />
              </Link>
            )}
          </div>
          <AgentsAtWork root={root} streaming={streaming} className="mt-3" />
        </SheetHeader>
        <div className="flex-1 overflow-y-auto p-5 scrollbar-thin" aria-live="polite">
          {stream.recorded && <RecordedBanner info={stream.recorded} className="mb-4" />}
          {root ? <Trace node={root} projectId={projectId} streaming={streaming} thinkingOpen /> : null}
          {stream.error && !traceShowsError(root, stream.error) && (
            <p role="alert" className="mt-3 rounded-md bg-destructive/10 px-3 py-2 text-xs text-destructive">
              {stream.error}
            </p>
          )}
        </div>
        <div className="flex items-center justify-between gap-2 border-t px-5 py-3">
          <UsageMeter usage={stream.usage} live />
          {streaming ? (
            <Button size="sm" variant="outline" onClick={onStop}>
              <Square className="size-3 fill-current" /> Stop
            </Button>
          ) : (
            <Button size="sm" variant="outline" onClick={() => onOpenChange(false)}>
              Close
            </Button>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}
