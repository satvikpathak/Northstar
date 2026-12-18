"use client";

/** Admin > Agents: edit each agent's model, effort, tools and system prompt (api.admin.agents), or reset it. */

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, Lock, RotateCcw, Save, Search, ShieldCheck, Undo2 } from "lucide-react";
import { toast } from "sonner";
import { AgentAvatar } from "@/components/agent-badge";
import { EmptyState, ErrorState } from "@/components/states";
import { ConfirmDialog } from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Kbd } from "@/components/ui/kbd";
import { Field, Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { Tooltip } from "@/components/ui/tooltip";
import { AGENT_ORDER, agentMeta } from "@/lib/agents";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { EFFORTS, MODELS } from "@/lib/config";
import { qk } from "@/lib/queries";
import type { AgentConfig, AgentConfigUpdate, Effort, ToolInfo } from "@/lib/types";
import { cn, timeAgo } from "@/lib/utils";

type Draft = Required<AgentConfigUpdate>;

const EFFORT_HELP: Record<Effort, string> = {
  low: "Fastest and cheapest. Short reasoning; good for simple routing.",
  medium: "Balanced default for most agents.",
  high: "Deeper reasoning for scoping and reviews.",
  xhigh: "Very thorough. Slower and more tokens.",
  max: "Maximum reasoning budget. Use sparingly.",
};

const MODEL_HELP: Record<string, string> = {
  "claude-opus-5-5": "Most capable",
  "claude-sonnet-5-5": "Fast and capable",
  "claude-haiku-5-5": "Fastest, lowest cost",
};

function toDraft(a: AgentConfig): Draft {
  return {
    model: a.model,
    effort: a.effort,
    enabled: a.enabled,
    max_steps: a.max_steps,
    tools: [...a.tools],
    system_prompt: a.system_prompt,
  };
}

function sameTools(a: string[], b: string[]) {
  if (a.length !== b.length) return false;
  const s = new Set(a);
  return b.every((t) => s.has(t));
}

function changedFields(a: AgentConfig, d: Draft): AgentConfigUpdate {
  const out: AgentConfigUpdate = {};
  if (a.model !== d.model) out.model = d.model;
  if (a.effort !== d.effort) out.effort = d.effort;
  if (a.enabled !== d.enabled) out.enabled = d.enabled;
  if (a.max_steps !== d.max_steps) out.max_steps = d.max_steps;
  if (!sameTools(a.tools, d.tools)) out.tools = d.tools;
  if (a.system_prompt !== d.system_prompt) out.system_prompt = d.system_prompt;
  return out;
}

function sortAgents(list: AgentConfig[]): AgentConfig[] {
  const order = AGENT_ORDER as readonly string[];
  return [...list].sort((a, b) => {
    const ia = order.indexOf(a.key);
    const ib = order.indexOf(b.key);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
  });
}

function ToolPicker({ tools, selected, onChange, disabled }: { tools: ToolInfo[]; selected: string[]; onChange: (t: string[]) => void; disabled?: boolean }) {
  const [q, setQ] = React.useState("");
  const known = new Set(tools.map((t) => t.name));
  const unknown = selected.filter((t) => !known.has(t)).map((name) => ({ name, description: "Not in the tool registry", requires_approval: false }));
  const all = [...tools, ...unknown];
  const query = q.trim().toLowerCase();
  const shown = query ? all.filter((t) => t.name.toLowerCase().includes(query) || t.description.toLowerCase().includes(query)) : all;
  const toggle = (name: string, on: boolean) => onChange(on ? [...selected, name] : selected.filter((t) => t !== name));

  return (
    <div className="rounded-lg border">
      <div className="flex items-center gap-2 border-b px-3 py-2">
        <Search className="size-3.5 text-muted-foreground" />
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Filter tools"
          aria-label="Filter tools"
          className="min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-muted-foreground/70"
        />
        <span className="shrink-0 text-xs text-muted-foreground tabular-nums">
          {selected.length} of {all.length} enabled
        </span>
      </div>
      <ul className="max-h-80 divide-y overflow-y-auto scrollbar-thin">
        {shown.map((t) => {
          const id = `tool-${t.name}`;
          const on = selected.includes(t.name);
          return (
            <li key={t.name} className={cn("flex items-start gap-3 px-3 py-2.5 transition-colors", on && "bg-primary/[0.03]")}>
              <Checkbox id={id} checked={on} onCheckedChange={(v) => toggle(t.name, v === true)} disabled={disabled} className="mt-0.5" />
              <label htmlFor={id} className="min-w-0 flex-1 cursor-pointer">
                <span className="flex flex-wrap items-center gap-1.5">
                  <span className="font-mono text-[13px] font-medium">{t.name}</span>
                  {t.requires_approval && (
                    <Badge variant="warning">
                      <ShieldCheck /> needs approval
                    </Badge>
                  )}
                  {!known.has(t.name) && <Badge variant="danger">unknown</Badge>}
                </span>
                <span className="mt-0.5 block text-xs text-muted-foreground">{t.description}</span>
              </label>
            </li>
          );
        })}
        {shown.length === 0 && <li className="px-3 py-6 text-center text-xs text-muted-foreground">No tools match “{q}”.</li>}
      </ul>
    </div>
  );
}

function AgentEditor({ agent, tools, toolsError, isAdmin, draft, setDraft }: {
  agent: AgentConfig;
  tools: ToolInfo[];
  toolsError: boolean;
  isAdmin: boolean;
  draft: Draft;
  setDraft: React.Dispatch<React.SetStateAction<Draft | null>>;
}) {
  const qc = useQueryClient();
  const m = agentMeta(agent.key);
  const changes = changedFields(agent, draft);
  const dirty = Object.keys(changes).length > 0;
  const promptRef = React.useRef<HTMLTextAreaElement>(null);

  const save = useMutation({
    mutationFn: (snapshot: Draft) => api.admin.updateAgent(agent.key, changedFields(agent, snapshot)),
    onSuccess: (updated, snapshot) => {
      qc.setQueryData<AgentConfig[]>(qk.agents, (prev) => prev?.map((a) => (a.key === updated.key ? updated : a)));
      qc.invalidateQueries({ queryKey: qk.agents });
      // Keep edits made while the request was in flight.
      setDraft((cur) => (cur === snapshot ? toDraft(updated) : cur));
      toast.success(`${m.name} saved`, { description: "The next run uses the new settings." });
    },
    onError: (e) => toast.error("Could not save", { description: e.message }),
  });

  const reset = useMutation({
    mutationFn: () => api.admin.resetAgent(agent.key),
    onSuccess: (updated) => {
      qc.setQueryData<AgentConfig[]>(qk.agents, (prev) => prev?.map((a) => (a.key === updated.key ? updated : a)));
      qc.invalidateQueries({ queryKey: qk.agents });
      setDraft(toDraft(updated));
      toast.success(`${m.name} reset to default`);
    },
    onError: (e) => toast.error("Could not reset", { description: e.message }),
  });

  const stepsInvalid = !Number.isInteger(draft.max_steps) || draft.max_steps < 1 || draft.max_steps > 50;
  const promptEmpty = !draft.system_prompt.trim();
  const canSave = dirty && !stepsInvalid && !promptEmpty && !save.isPending;

  const saveRef = React.useRef(() => {});
  saveRef.current = () => {
    if (canSave) save.mutate(draft);
  };

  React.useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        saveRef.current();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const prompt = draft.system_prompt;
  const lines = prompt ? prompt.split("\n").length : 0;
  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setDraft((d) => (d ? { ...d, [k]: v } : d));

  const resetButton = (
    <Button variant="outline" size="sm" disabled={!isAdmin || reset.isPending} loading={reset.isPending}>
      {!reset.isPending && <RotateCcw />} Reset to default
    </Button>
  );

  return (
    <Card className="min-w-0 overflow-hidden">
      <div className={cn("flex flex-col gap-3 border-b p-5 sm:flex-row sm:items-start sm:justify-between", m.bg)}>
        <div className="flex min-w-0 items-start gap-3">
          <AgentAvatar agent={agent.key} className="size-10 rounded-xl [&_svg]:size-5" />
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-base font-semibold tracking-tight">{agent.name}</h2>
              <code className="rounded bg-background/70 px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground">{agent.key}</code>
              {!draft.enabled && <Badge variant="secondary">Disabled</Badge>}
            </div>
            <p className="mt-1 text-[13px] text-muted-foreground">{agent.description || m.role}</p>
            <p className="mt-1 text-[11px] text-muted-foreground">Last updated {timeAgo(agent.updated_at)}</p>
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-2.5">
          <Label htmlFor="agent-enabled" className="text-xs text-muted-foreground">
            {draft.enabled ? "Enabled" : "Disabled"}
          </Label>
          <Switch id="agent-enabled" checked={draft.enabled} onCheckedChange={(v) => set("enabled", v)} />
        </div>
      </div>

      <div className="grid gap-6 p-5">
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Model" htmlFor="agent-model" hint={MODEL_HELP[draft.model] ?? "Custom model id"}>
            <Select value={draft.model} onValueChange={(v) => set("model", v)}>
              <SelectTrigger id="agent-model" className="font-mono text-[13px]">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {[...new Set([...MODELS, draft.model])].map((mo) => (
                  <SelectItem key={mo} value={mo} className="font-mono text-[13px]">
                    {mo}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
          <Field label="Effort" htmlFor="agent-effort" hint={EFFORT_HELP[draft.effort]}>
            <Select value={draft.effort} onValueChange={(v) => set("effort", v as Effort)}>
              <SelectTrigger id="agent-effort" className="capitalize">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {EFFORTS.map((e) => (
                  <SelectItem key={e} value={e} className="capitalize">
                    {e}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
          <Field label="Max steps" htmlFor="agent-steps" error={stepsInvalid ? "Between 1 and 50" : undefined} hint="Tool-loop iterations before the run stops">
            <Input
              id="agent-steps"
              type="number"
              min={1}
              max={50}
              value={Number.isNaN(draft.max_steps) ? "" : draft.max_steps}
              onChange={(e) => set("max_steps", e.target.value === "" ? Number.NaN : Number(e.target.value))}
              aria-invalid={stepsInvalid}
            />
          </Field>
        </div>

        <div className="grid gap-1.5">
          <Label>Tools</Label>
          {toolsError ? (
            <p className="rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2 text-xs text-destructive">Couldn&apos;t load the tool registry. Current tools: {draft.tools.join(", ") || "none"}.</p>
          ) : (
            <ToolPicker tools={tools} selected={draft.tools} onChange={(t) => set("tools", t)} />
          )}
          <p className="text-xs text-muted-foreground">Tools marked “needs approval” create proposals that the student must accept.</p>
        </div>

        <div className="grid gap-1.5">
          <div className="flex items-end justify-between gap-2">
            <Label htmlFor="agent-prompt">System prompt</Label>
            <span className="font-mono text-[11px] text-muted-foreground tabular-nums">
              {lines} lines · {prompt.length.toLocaleString()} chars · ~{Math.ceil(prompt.length / 4).toLocaleString()} tokens
            </span>
          </div>
          <Textarea
            id="agent-prompt"
            ref={promptRef}
            value={prompt}
            onChange={(e) => set("system_prompt", e.target.value)}
            spellCheck={false}
            aria-invalid={promptEmpty}
            className="min-h-[26rem] resize-y bg-muted/30 font-mono text-[13px] leading-6 [tab-size:2]"
          />
          {promptEmpty && <p className="text-xs text-destructive">The system prompt cannot be empty.</p>}
        </div>
      </div>

      <div className="sticky bottom-0 flex flex-col gap-3 border-t bg-card/95 px-5 py-3 backdrop-blur sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          {dirty ? (
            <>
              <span className="size-2 rounded-full bg-amber-500" aria-hidden />
              <span>
                Unsaved: {Object.keys(changes).map((k) => k.replace("_", " ")).join(", ")}
              </span>
            </>
          ) : (
            <span>All changes saved</span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {isAdmin ? (
            <ConfirmDialog
              trigger={resetButton}
              title={`Reset ${agent.name} to default?`}
              description="The prompt, model, effort, tools and step limit are restored from seeds/agents.yaml. Unsaved edits are lost."
              confirmLabel="Reset"
              onConfirm={() => reset.mutate()}
            />
          ) : (
            <Tooltip content="Only admins can reset agents">
              <span tabIndex={0} className="inline-flex rounded-md">
                {resetButton}
              </span>
            </Tooltip>
          )}
          <Button variant="ghost" size="sm" disabled={!dirty || save.isPending} onClick={() => setDraft(toDraft(agent))}>
            <Undo2 /> Discard
          </Button>
          <Button write size="sm" disabled={!canSave} loading={save.isPending} onClick={() => save.mutate(draft)}>
            {!save.isPending && <Save />} Save
            <Kbd className="ml-1 hidden border-primary-foreground/30 bg-primary-foreground/15 text-primary-foreground sm:inline-flex">⌘S</Kbd>
          </Button>
        </div>
      </div>
    </Card>
  );
}

export default function AdminAgentsPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const agents = useQuery({ queryKey: qk.agents, queryFn: api.admin.agents });
  const tools = useQuery({ queryKey: qk.tools, queryFn: api.admin.tools, staleTime: 5 * 60_000 });
  const list = React.useMemo(() => sortAgents(agents.data ?? []), [agents.data]);
  const [selected, setSelected] = React.useState<string | null>(null);
  const [drafts, setDrafts] = React.useState<Record<string, Draft>>({});

  const current = list.find((a) => a.key === selected) ?? list[0];
  const draft = current ? (drafts[current.key] ?? toDraft(current)) : null;
  const isDirty = (a: AgentConfig) => !!drafts[a.key] && Object.keys(changedFields(a, drafts[a.key])).length > 0;
  const dirty = !!current && isDirty(current);

  const setDraft: React.Dispatch<React.SetStateAction<Draft | null>> = React.useCallback(
    (action) => {
      if (!current) return;
      const key = current.key;
      setDrafts((all) => {
        const prev = all[key] ?? toDraft(current);
        const next = typeof action === "function" ? action(prev) : action;
        const copy = { ...all };
        if (next) copy[key] = next;
        else delete copy[key];
        return copy;
      });
    },
    [current],
  );

  React.useEffect(() => {
    if (!dirty) return;
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [dirty]);

  function choose(key: string) {
    if (!current || key === current.key) return;
    if (dirty) {
      if (!window.confirm(`You have unsaved changes to ${current.name}. Discard them?`)) return;
      setDrafts((all) => {
        const copy = { ...all };
        delete copy[current.key];
        return copy;
      });
    }
    setSelected(key);
  }

  if (agents.isLoading) {
    return (
      <div className="grid gap-4 lg:grid-cols-[16rem_1fr]">
        <div className="grid content-start gap-2">
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} className="h-14 rounded-lg" />
          ))}
        </div>
        <Skeleton className="h-[40rem] rounded-xl" />
      </div>
    );
  }
  if (agents.isError) return <ErrorState error={agents.error} onRetry={() => agents.refetch()} title="Couldn't load agent settings" />;
  if (!list.length || !current) return <EmptyState icon={Bot} title="No agents configured" description="The default agents are created when the server starts." />;

  return (
    <div className="grid items-start gap-4 lg:grid-cols-[16rem_1fr]">
      <div role="listbox" aria-label="Agents" className="flex gap-2 overflow-x-auto pb-1 scrollbar-thin lg:sticky lg:top-20 lg:grid lg:overflow-visible lg:pb-0">
        {list.map((a) => {
          const active = a.key === current.key;
          return (
            <button
              key={a.key}
              role="option"
              aria-selected={active}
              onClick={() => choose(a.key)}
              className={cn(
                "flex min-w-52 items-center gap-3 rounded-lg border bg-card p-2.5 text-left transition-colors outline-none hover:bg-accent/60 focus-visible:ring-2 focus-visible:ring-ring lg:min-w-0",
                active && "bg-accent/60 ring-1 ring-primary/25",
              )}
            >
              <AgentAvatar agent={a.key} className="size-8" />
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-1.5">
                  <span className="truncate text-sm font-medium">{a.name}</span>
                  {isDirty(a) && <span className="size-1.5 shrink-0 rounded-full bg-amber-500" title="Unsaved changes" aria-label="Unsaved changes" />}
                </span>
                <span className="block truncate font-mono text-[11px] text-muted-foreground">{a.model}</span>
              </span>
              <span
                className={cn("size-2 shrink-0 rounded-full", a.enabled ? "bg-emerald-500" : "bg-zinc-400")}
                title={a.enabled ? "Enabled" : "Disabled"}
                aria-label={a.enabled ? "Enabled" : "Disabled"}
              />
            </button>
          );
        })}
        {!isAdmin && (
          <p className="hidden items-start gap-1.5 px-1 pt-2 text-[11px] text-muted-foreground lg:flex">
            <Lock className="mt-px size-3 shrink-0" /> Faculty can edit agents; only admins can reset them to defaults.
          </p>
        )}
      </div>
      {draft ? (
        <AgentEditor
          key={current.key}
          agent={current}
          tools={tools.data ?? []}
          toolsError={tools.isError}
          isAdmin={isAdmin}
          draft={draft}
          setDraft={setDraft}
        />
      ) : null}
    </div>
  );
}
