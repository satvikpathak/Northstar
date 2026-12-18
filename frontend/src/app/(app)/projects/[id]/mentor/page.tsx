"use client";

/** Mentor chat page: streams the mentor agent via useAgentStream and shows the live trace beside the chat. */

import { RecordedBanner } from "@/components/trace/recorded-banner";
import type { RecordedInfo } from "@/lib/types";
import * as React from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, ListTree, PanelRightClose, PanelRightOpen, UserRound } from "lucide-react";
import { AgentAvatar } from "@/components/agent-badge";
import { RunStatusBadge } from "@/components/health";
import { Markdown } from "@/components/markdown";
import { Composer } from "@/components/mentor/composer";
import { useProjectId } from "@/components/project/use-project-id";
import { ErrorState } from "@/components/states";
import { Trace } from "@/components/trace/trace";
import { AgentsAtWork, Cursor as AgentCursor } from "@/components/trace/agents-at-work";
import { AGENTS } from "@/lib/agents";
import { UsageMeter } from "@/components/trace/usage-meter";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { qk } from "@/lib/queries";
import { runFromSteps, traceShowsError, type RunNode, type Usage } from "@/lib/trace";
import type { ChatMessage } from "@/lib/types";
import { useAgentStream } from "@/lib/use-agent-stream";
import { cn, timeAgo } from "@/lib/utils";

interface Turn {
  id: string;
  user: string;
  root: RunNode | null;
  usage: Usage;
  status: "streaming" | "done" | "error" | "aborted" | "idle";
  error: string | null;
  recorded?: RecordedInfo | null;
}

const SUGGESTIONS = [
  "Refine our scope into SMART objectives with a feasibility score",
  "Find public datasets and key papers for our project",
  "Plan our milestones so we hit the deadline",
  "What should we focus on this week?",
];

type Selected = { type: "turn"; id: string } | { type: "run"; runId: number } | null;

function UserBubble({ text }: { text: string }) {
  return (
    <div className="flex justify-end gap-2.5">
      <div className="max-w-[85%] rounded-2xl rounded-tr-md bg-primary px-3.5 py-2 text-sm whitespace-pre-wrap text-primary-foreground shadow-xs">{text}</div>
      <span className="grid size-7 shrink-0 place-items-center rounded-full bg-muted text-muted-foreground" aria-hidden>
        <UserRound className="size-3.5" />
      </span>
    </div>
  );
}

function AssistantShell({ children, footer, onShowTrace, active }: { children: React.ReactNode; footer?: React.ReactNode; onShowTrace?: () => void; active?: boolean }) {
  return (
    <div className="flex gap-2.5">
      <AgentAvatar agent="mentor" />
      <div className={cn("min-w-0 flex-1 rounded-2xl rounded-tl-md border bg-card px-3.5 py-3 shadow-xs", active && "ring-1 ring-primary/30")}>
        {children}
        {(footer || onShowTrace) && (
          <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 border-t pt-2 text-[11px] text-muted-foreground">
            {footer}
            {onShowTrace && (
              <button onClick={onShowTrace} className="ml-auto inline-flex items-center gap-1 rounded hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
                <ListTree className="size-3" /> Trace
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function HistoryRunTrace({ runId, projectId }: { runId: number; projectId: string }) {
  const run = useQuery({ queryKey: qk.run(runId), queryFn: () => api.runs.get(runId) });
  if (run.isLoading) return <Skeleton className="h-40" />;
  if (run.isError || !run.data) return <ErrorState error={run.error} onRetry={() => run.refetch()} />;
  const node = runFromSteps(run.data, run.data.steps ?? []);
  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <RunStatusBadge status={run.data.status} />
        <span className="font-mono text-muted-foreground">{run.data.model}</span>
        <Link prefetch={false} href={`/runs/${runId}`} className="ml-auto text-muted-foreground underline-offset-2 hover:text-foreground hover:underline">
          See every step
        </Link>
      </div>
      <Trace node={node} projectId={projectId} thinkingOpen hideText />
      <UsageMeter usage={node.usage} />
    </div>
  );
}

function TracePanel({ selected, turns, projectId, live }: { selected: Selected; turns: Turn[]; projectId: string; live: { root: RunNode | null; streaming: boolean; turnId: string | null } }) {
  if (!selected) {
    return (
      <div className="grid gap-5">
        <p className="text-sm text-pretty text-muted-foreground">Send a message to see each step the agents take: their reasoning, tool calls, delegations and proposals.</p>
        <div>
          <p className="label-muted">Who can appear here</p>
          <ul className="mt-2 divide-y border-y">
            {Object.values(AGENTS).map((a) => (
              <li key={a.key} className="flex items-baseline gap-2.5 py-2 text-[13px]">
                <AgentCursor className="translate-y-0.5 opacity-70" />
                <span className="shrink-0 font-medium whitespace-nowrap">{a.name}</span>
                <span className="min-w-0 truncate text-muted-foreground" title={a.role}>
                  {a.role}
                </span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    );
  }
  if (selected.type === "run") return <HistoryRunTrace runId={selected.runId} projectId={projectId} />;
  const turn = turns.find((t) => t.id === selected.id);
  const isLive = live.turnId === selected.id && live.streaming;
  const root = isLive ? live.root : turn?.root;
  if (!root) return <p className="text-sm text-muted-foreground">Waiting for the first event…</p>;
  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <RunStatusBadge status={isLive ? "running" : root.status === "pending" ? "running" : root.status} />
        {root.model && <span className="font-mono text-muted-foreground">{root.model}</span>}
        {root.runId != null && root.runId > 0 && (
          <Link prefetch={false} href={`/runs/${root.runId}`} className="ml-auto text-muted-foreground underline-offset-2 hover:text-foreground hover:underline">
            See every step
          </Link>
        )}
      </div>
      <AgentsAtWork root={root} streaming={isLive} />
      <Trace node={root} projectId={projectId} streaming={isLive} thinkingOpen hideText />
    </div>
  );
}

export default function MentorPage() {
  const id = useProjectId();
  const qc = useQueryClient();
  const history = useQuery({ queryKey: qk.chat(id), queryFn: () => api.chat.history(id), staleTime: Infinity, refetchOnMount: "always" });
  const [turns, setTurns] = React.useState<Turn[]>([]);
  const [liveTurnId, setLiveTurnId] = React.useState<string | null>(null);
  const [selected, setSelected] = React.useState<Selected>(null);
  const [panelOpen, setPanelOpen] = React.useState(true);
  const [sheetOpen, setSheetOpen] = React.useState(false);
  const scrollRef = React.useRef<HTMLDivElement>(null);
  const stickRef = React.useRef(true);

  const stream = useAgentStream({
    onDone: (s) => {
      setTurns((prev) => prev.map((t) => (t.id === liveTurnIdRef.current ? { ...t, root: s.root, usage: s.usage, status: s.status, error: s.error, recorded: s.recorded } : t)));
      setLiveTurnId(null);
      // Specialists may have created proposals, datasets or reviews.
      qc.invalidateQueries({ queryKey: qk.project(id) });
      qc.invalidateQueries({ queryKey: qk.proposals(id) });
      qc.invalidateQueries({ queryKey: qk.runs(id) });
      qc.invalidateQueries({ queryKey: qk.projects });
    },
  });
  const liveTurnIdRef = React.useRef<string | null>(null);
  liveTurnIdRef.current = liveTurnId;

  const send = React.useCallback(
    (text: string) => {
      const tid = `turn-${Date.now()}`;
      setTurns((prev) => [...prev, { id: tid, user: text, root: null, usage: { input_tokens: 0, output_tokens: 0, cost_usd: 0 }, status: "streaming", error: null }]);
      setLiveTurnId(tid);
      liveTurnIdRef.current = tid;
      setSelected({ type: "turn", id: tid });
      stickRef.current = true;
      void stream.start("mentor", (signal) => api.chat.send(id, text, signal));
    },
    [id, stream],
  );

  // Session token + cost counter (live run included).
  const session = turns.reduce(
    (acc, t) => {
      const u = t.id === liveTurnId ? stream.usage : t.usage;
      return { input_tokens: acc.input_tokens + u.input_tokens, output_tokens: acc.output_tokens + u.output_tokens, cost_usd: acc.cost_usd + u.cost_usd };
    },
    { input_tokens: 0, output_tokens: 0, cost_usd: 0 },
  );

  // Keep the view pinned to the bottom while streaming unless the user scrolled up.
  React.useEffect(() => {
    const el = scrollRef.current;
    if (el && stickRef.current) el.scrollTop = el.scrollHeight;
  }, [stream.root, turns, history.data]);

  const onScroll = () => {
    const el = scrollRef.current;
    if (!el) return;
    stickRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
  };

  const showTrace = (s: Selected) => {
    setSelected(s);
    setPanelOpen(true);
    if (typeof window !== "undefined" && window.matchMedia("(max-width: 1023px)").matches) setSheetOpen(true);
  };

  const messages: ChatMessage[] = history.data ?? [];
  const empty = !history.isLoading && messages.length === 0 && turns.length === 0;
  const panel = <TracePanel selected={selected} turns={turns} projectId={id} live={{ root: stream.root, streaming: stream.isStreaming, turnId: liveTurnId }} />;

  return (
    <div className="-my-6 flex h-[calc(100dvh-12.5rem)] min-h-[520px] gap-4 py-4 lg:h-[calc(100dvh-15rem)]">
      <section className="flex min-w-0 flex-1 flex-col" aria-label="Mentor chat">
        <div className="mb-3 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <AgentAvatar agent="mentor" />
            <div>
              <h2 className="text-sm font-semibold">Mentor</h2>
              <p className="text-[11px] text-muted-foreground">Delegates to Scope, Datasets, Planner and Reviewer</p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <UsageMeter usage={session} className="hidden sm:inline-flex" live />
            <Button
              size="icon-sm"
              variant="ghost"
              aria-label={panelOpen ? "Hide trace panel" : "Show trace panel"}
              className="hidden lg:inline-flex"
              onClick={() => setPanelOpen((o) => !o)}
            >
              {panelOpen ? <PanelRightClose /> : <PanelRightOpen />}
            </Button>
            <Button size="sm" variant="outline" className="lg:hidden" onClick={() => setSheetOpen(true)}>
              <ListTree /> Trace
            </Button>
          </div>
        </div>

        <div ref={scrollRef} onScroll={onScroll} className="flex-1 overflow-y-auto rounded-xl border bg-muted/20 p-3 scrollbar-thin sm:p-5" aria-live="polite">
          {history.isLoading ? (
            <div className="grid gap-4">
              <Skeleton className="ml-auto h-10 w-2/3 rounded-2xl" />
              <Skeleton className="h-28 w-4/5 rounded-2xl" />
            </div>
          ) : history.isError ? (
            <ErrorState error={history.error} onRetry={() => history.refetch()} title="Couldn't load the conversation" />
          ) : empty ? (
            <div className="mx-auto flex min-h-full w-full max-w-xl flex-col justify-center py-4">
              <div className="motion-enter flex items-center gap-2 text-xs text-muted-foreground">
                <AgentAvatar agent="mentor" className="size-6 rounded-md [&_svg]:size-3.5" />
                Mentor
              </div>
              <h3 className="motion-enter mt-4 font-display-tight text-[clamp(1.75rem,3.2vw,2.5rem)] text-balance" style={{ "--i": 1 } as React.CSSProperties}>
                How can I help with your project?
              </h3>
              <p className="motion-enter mt-3 max-w-md text-sm text-pretty text-muted-foreground" style={{ "--i": 2 } as React.CSSProperties}>
                I can answer directly or bring in a specialist. Anything that changes your project comes back to you as a proposal.
              </p>
              <ol className="mt-7 divide-y border-y">
                {SUGGESTIONS.map((text, i) => (
                  <li key={text} className="motion-enter" style={{ "--i": i + 3 } as React.CSSProperties}>
                    <button
                      onClick={() => send(text)}
                      className="group flex w-full items-baseline gap-4 py-3 text-left text-sm transition-colors outline-none hover:text-foreground focus-visible:bg-accent/40 focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset"
                    >
                      <span className="font-mono text-[11px] text-muted-foreground tabular-nums" aria-hidden>
                        0{i + 1}
                      </span>
                      <span className="flex-1">{text}</span>
                      <ArrowUpRight
                        className="size-4 shrink-0 translate-y-0.5 text-muted-foreground transition-transform duration-200 group-hover:translate-x-0.5 group-hover:-translate-y-0 group-hover:text-foreground motion-reduce:transition-none"
                        aria-hidden
                      />
                    </button>
                  </li>
                ))}
              </ol>
            </div>
          ) : (
            <div className="mx-auto grid max-w-3xl gap-5">
              {messages.map((m) =>
                m.role === "user" ? (
                  <UserBubble key={`h${m.id}`} text={m.content} />
                ) : (
                  <AssistantShell
                    key={`h${m.id}`}
                    active={selected?.type === "run" && selected.runId === m.run_id}
                    footer={<span>{timeAgo(m.created_at)}</span>}
                    onShowTrace={m.run_id ? () => showTrace({ type: "run", runId: m.run_id! }) : undefined}
                  >
                    <Markdown>{m.content}</Markdown>
                  </AssistantShell>
                ),
              )}
              {turns.map((t) => {
                const isLive = t.id === liveTurnId;
                const root = isLive ? stream.root : t.root;
                const status = isLive ? stream.status : t.status;
                return (
                  <React.Fragment key={t.id}>
                    <UserBubble text={t.user} />
                    <AssistantShell
                      active={selected?.type === "turn" && selected.id === t.id}
                      onShowTrace={() => showTrace({ type: "turn", id: t.id })}
                      footer={<UsageMeter usage={isLive ? stream.usage : t.usage} />}
                    >
                      {(isLive ? stream.recorded : t.recorded) && <RecordedBanner info={(isLive ? stream.recorded : t.recorded)!} className="mb-3" />}
                      {root ? <Trace node={root} projectId={id} streaming={isLive && status === "streaming"} /> : null}
                      {(isLive ? stream.error : t.error) && !traceShowsError(root, isLive ? stream.error : t.error) && (
                        <p role="alert" className="mt-2 rounded-md bg-destructive/10 px-3 py-2 text-xs text-destructive">
                          {isLive ? stream.error : t.error}
                        </p>
                      )}
                      {status === "aborted" && <p className="mt-2 text-xs text-muted-foreground">Stopped.</p>}
                    </AssistantShell>
                  </React.Fragment>
                );
              })}
            </div>
          )}
        </div>

        <div className="mx-auto mt-3 w-full max-w-3xl">
          <Composer onSend={send} onStop={stream.abort} streaming={stream.isStreaming} />
        </div>
      </section>

      {panelOpen && (
        <aside className="hidden w-[380px] shrink-0 flex-col overflow-hidden rounded-xl border bg-card lg:flex" aria-label="Agent trace">
          <div className="flex items-center justify-between border-b px-4 py-3">
            <h2 className="text-sm font-semibold">Agent trace</h2>
            <UsageMeter usage={session} />
          </div>
          <div className="flex-1 overflow-y-auto p-4 scrollbar-thin">{panel}</div>
        </aside>
      )}
      <Sheet open={sheetOpen} onOpenChange={setSheetOpen}>
        <SheetContent>
          <SheetHeader>
            <SheetTitle>Agent trace</SheetTitle>
            <SheetDescription asChild>
              <div>
                <UsageMeter usage={session} />
              </div>
            </SheetDescription>
          </SheetHeader>
          <div className="flex-1 overflow-y-auto p-5 scrollbar-thin">{panel}</div>
        </SheetContent>
      </Sheet>
    </div>
  );
}
