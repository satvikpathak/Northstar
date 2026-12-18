"use client";

/** Admin > Checklists: create, edit and delete the review checklists (items, stages, weights) the reviewer uses. */

import * as React from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowDown, ArrowUp, ListChecks, Plus, Save, Trash2, Undo2 } from "lucide-react";
import { toast } from "sonner";
import { EmptyState, ErrorState } from "@/components/states";
import { ConfirmDialog } from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { Tooltip } from "@/components/ui/tooltip";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { qk, useChecklists } from "@/lib/queries";
import type { Checklist, ChecklistInput, ChecklistItem, ChecklistStage } from "@/lib/types";
import { cn, timeAgo } from "@/lib/utils";

const STAGES: ChecklistStage[] = ["proposal", "midterm", "final", "any"];
const SLUG_RE = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const ID_RE = /^[a-z0-9][a-z0-9_-]*$/i;

interface Row extends ChecklistItem {
  _uid: string;
}

interface Draft {
  id: number | null;
  slug: string;
  name: string;
  description: string;
  items: Row[];
  slugTouched: boolean;
}

let uidSeq = 0;
const uid = () => `r${++uidSeq}`;

function slugify(s: string): string {
  return s
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 60);
}

function fromChecklist(c: Checklist): Draft {
  return {
    id: c.id,
    slug: c.slug,
    name: c.name,
    description: c.description ?? "",
    items: c.items.map((i) => ({ ...i, description: i.description ?? "", evidence: i.evidence ?? "", _uid: uid() })),
    slugTouched: true,
  };
}

function blankDraft(): Draft {
  return { id: null, slug: "", name: "", description: "", items: [newItem([])], slugTouched: false };
}

function newItem(existing: Row[]): Row {
  let n = existing.length + 1;
  const ids = new Set(existing.map((i) => i.id));
  while (ids.has(`item-${n}`)) n++;
  return { _uid: uid(), id: `item-${n}`, title: "", description: "", stage: "any", weight: 10, evidence: "" };
}

function toInput(d: Draft): ChecklistInput {
  return {
    slug: d.slug.trim(),
    name: d.name.trim(),
    description: d.description.trim(),
    items: d.items.map(({ _uid: _u, ...i }) => ({ ...i, id: i.id.trim(), title: i.title.trim(), weight: Number(i.weight) || 0 })),
  };
}

function validate(d: Draft) {
  const errors: { name?: string; slug?: string; items: Record<string, { id?: string; title?: string; weight?: string }> } = { items: {} };
  if (!d.name.trim()) errors.name = "Name is required";
  if (!SLUG_RE.test(d.slug.trim())) errors.slug = "Lowercase letters, numbers and single hyphens";
  const seen = new Map<string, number>();
  for (const i of d.items) seen.set(i.id.trim(), (seen.get(i.id.trim()) ?? 0) + 1);
  for (const i of d.items) {
    const e: { id?: string; title?: string; weight?: string } = {};
    const id = i.id.trim();
    if (!id) e.id = "Required";
    else if (!ID_RE.test(id)) e.id = "Letters, numbers, - and _";
    else if ((seen.get(id) ?? 0) > 1) e.id = "Must be unique";
    if (!i.title.trim()) e.title = "Required";
    if (!Number.isFinite(Number(i.weight)) || Number(i.weight) < 0) e.weight = "0 or more";
    if (Object.keys(e).length) errors.items[i._uid] = e;
  }
  const valid = !errors.name && !errors.slug && Object.keys(errors.items).length === 0 && d.items.length > 0;
  return { errors, valid };
}

function sameDraft(a: Draft, b: Draft) {
  return JSON.stringify(toInput(a)) === JSON.stringify(toInput(b));
}

function ItemEditor({
  row,
  index,
  count,
  errors,
  showErrors,
  onChange,
  onMove,
  onDelete,
}: {
  row: Row;
  index: number;
  count: number;
  errors?: { id?: string; title?: string; weight?: string };
  showErrors: boolean;
  onChange: (patch: Partial<Row>) => void;
  onMove: (dir: -1 | 1) => void;
  onDelete: () => void;
}) {
  const e = showErrors ? errors : undefined;
  const p = `item-${row._uid}`;
  return (
    <li className="rounded-lg border bg-card p-3 sm:p-4">
      <div className="mb-3 flex items-center gap-2">
        <span className="grid size-6 shrink-0 place-items-center rounded-md bg-muted font-mono text-[11px] font-semibold text-muted-foreground tabular-nums">{index + 1}</span>
        <span className="min-w-0 flex-1 truncate text-sm font-medium">{row.title || <span className="text-muted-foreground">Untitled item</span>}</span>
        <div className="flex shrink-0 items-center gap-0.5">
          <Button type="button" variant="ghost" size="icon-sm" disabled={index === 0} onClick={() => onMove(-1)} aria-label={`Move item ${index + 1} up`}>
            <ArrowUp />
          </Button>
          <Button type="button" variant="ghost" size="icon-sm" disabled={index === count - 1} onClick={() => onMove(1)} aria-label={`Move item ${index + 1} down`}>
            <ArrowDown />
          </Button>
          <Button type="button" variant="ghost" size="icon-sm" disabled={count <= 1} onClick={onDelete} aria-label={`Delete item ${index + 1}`} className="text-muted-foreground hover:text-destructive">
            <Trash2 />
          </Button>
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-12">
        <Field label="ID" htmlFor={`${p}-id`} error={e?.id} className="sm:col-span-3">
          <Input id={`${p}-id`} value={row.id} onChange={(ev) => onChange({ id: ev.target.value })} className="font-mono text-[13px]" aria-invalid={!!e?.id} />
        </Field>
        <Field label="Title" htmlFor={`${p}-title`} error={e?.title} className="sm:col-span-5">
          <Input id={`${p}-title`} value={row.title} onChange={(ev) => onChange({ title: ev.target.value })} aria-invalid={!!e?.title} />
        </Field>
        <Field label="Stage" htmlFor={`${p}-stage`} className="sm:col-span-2">
          <Select value={row.stage} onValueChange={(v) => onChange({ stage: v as ChecklistStage })}>
            <SelectTrigger id={`${p}-stage`} className="capitalize">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {STAGES.map((s) => (
                <SelectItem key={s} value={s} className="capitalize">
                  {s}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </Field>
        <Field label="Weight" htmlFor={`${p}-weight`} error={e?.weight} className="sm:col-span-2">
          <Input
            id={`${p}-weight`}
            type="number"
            min={0}
            step={1}
            value={Number.isNaN(row.weight) ? "" : row.weight}
            onChange={(ev) => onChange({ weight: ev.target.value === "" ? Number.NaN : Number(ev.target.value) })}
            aria-invalid={!!e?.weight}
          />
        </Field>
        <Field label="Description" htmlFor={`${p}-desc`} className="sm:col-span-7">
          <Textarea id={`${p}-desc`} rows={2} value={row.description} onChange={(ev) => onChange({ description: ev.target.value })} className="min-h-0" />
        </Field>
        <Field label="Evidence the reviewer looks for" htmlFor={`${p}-evidence`} className="sm:col-span-5">
          <Textarea id={`${p}-evidence`} rows={2} value={row.evidence} onChange={(ev) => onChange({ evidence: ev.target.value })} className="min-h-0" />
        </Field>
      </div>
    </li>
  );
}

export default function AdminChecklistsPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const checklists = useChecklists();
  const qc = useQueryClient();
  const [selected, setSelected] = React.useState<number | "new" | null>(null);
  const [draft, setDraft] = React.useState<Draft | null>(null);
  const [base, setBase] = React.useState<Draft | null>(null);
  const [showErrors, setShowErrors] = React.useState(false);
  // Each opened draft gets a session number, so a save that returns late only touches the draft it came from.
  const sessionRef = React.useRef(0);

  const list = React.useMemo(() => checklists.data ?? [], [checklists.data]);
  const dirty = !!draft && !!base && !sameDraft(draft, base);

  const open = React.useCallback((target: Checklist | "new") => {
    const d = target === "new" ? blankDraft() : fromChecklist(target);
    sessionRef.current += 1;
    setSelected(target === "new" ? "new" : target.id);
    setDraft(d);
    setBase(d);
    setShowErrors(false);
  }, []);

  // Open the first checklist once data arrives.
  React.useEffect(() => {
    if (selected === null && list.length) open(list[0]);
  }, [selected, list, open]);

  React.useEffect(() => {
    if (!dirty) return;
    const h = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", h);
    return () => window.removeEventListener("beforeunload", h);
  }, [dirty]);

  function choose(target: Checklist | "new") {
    const key = target === "new" ? "new" : target.id;
    if (key === selected) return;
    if (dirty && !window.confirm("You have unsaved changes to this checklist. Discard them?")) return;
    open(target);
  }

  const save = useMutation({
    mutationFn: ({ draft: d }: { draft: Draft; session: number }) => (d.id === null ? api.checklists.create(toInput(d)) : api.checklists.update(d.id, toInput(d))),
    onSuccess: (saved, submitted) => {
      qc.invalidateQueries({ queryKey: qk.checklists });
      qc.setQueryData<Checklist[]>(qk.checklists, (prev) => {
        if (!prev) return [saved];
        return prev.some((c) => c.id === saved.id) ? prev.map((c) => (c.id === saved.id ? saved : c)) : [...prev, saved];
      });
      const d = fromChecklist(saved);
      // Only touch the editor if the user is still on the checklist that was saved.
      if (sessionRef.current === submitted.session) {
        setSelected(saved.id);
        // Keep edits made while the request was in flight (but adopt the new id so the next save updates).
        setDraft((c) => (c === submitted.draft || !c ? d : { ...c, id: saved.id }));
        setBase(d);
        setShowErrors(false);
      }
      toast.success("Checklist saved", { description: "New reviews use the updated items and weights." });
    },
    onError: (e) => toast.error("Could not save checklist", { description: e.message }),
  });

  const remove = useMutation({
    mutationFn: (id: number) => api.checklists.remove(id),
    onSuccess: (_r, id) => {
      const rest = list.filter((c) => c.id !== id);
      qc.setQueryData<Checklist[]>(qk.checklists, rest);
      qc.invalidateQueries({ queryKey: qk.checklists });
      toast.success("Checklist deleted");
      if (rest.length) open(rest[0]);
      else {
        setSelected(null);
        sessionRef.current += 1;
        setDraft(null);
        setBase(null);
      }
    },
    onError: (e) => toast.error("Could not delete checklist", { description: e.message }),
  });

  if (checklists.isLoading) {
    return (
      <div className="grid gap-4 lg:grid-cols-[16rem_1fr]">
        <div className="grid content-start gap-2">
          {Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} className="h-16 rounded-lg" />
          ))}
        </div>
        <Skeleton className="h-[36rem] rounded-xl" />
      </div>
    );
  }
  if (checklists.isError) return <ErrorState error={checklists.error} onRetry={() => checklists.refetch()} title="Couldn't load checklists" />;

  const { errors, valid } = draft ? validate(draft) : { errors: { items: {} as Record<string, never> }, valid: false };
  const total = draft ? draft.items.reduce((s, i) => s + (Number(i.weight) || 0), 0) : 0;
  const update = (patch: Partial<Draft>) => setDraft((d) => (d ? { ...d, ...patch } : d));
  const updateItem = (u: string, patch: Partial<Row>) => setDraft((d) => (d ? { ...d, items: d.items.map((i) => (i._uid === u ? { ...i, ...patch } : i)) } : d));
  const move = (idx: number, dir: -1 | 1) =>
    setDraft((d) => {
      if (!d) return d;
      const items = [...d.items];
      const j = idx + dir;
      if (j < 0 || j >= items.length) return d;
      [items[idx], items[j]] = [items[j], items[idx]];
      return { ...d, items };
    });

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!draft) return;
    setShowErrors(true);
    if (!valid) {
      toast.error("Fix the highlighted fields first");
      return;
    }
    save.mutate({ draft, session: sessionRef.current });
  }

  return (
    <div className="grid items-start gap-4 lg:grid-cols-[16rem_1fr]">
      <div className="grid gap-2 lg:sticky lg:top-20">
        <Button write variant="outline" className="justify-start" onClick={() => choose("new")}>
          <Plus /> New checklist
        </Button>
        <ul className="flex gap-2 overflow-x-auto pb-1 scrollbar-thin lg:grid lg:overflow-visible lg:pb-0" aria-label="Checklists">
          {selected === "new" && (
            <li>
              <div className="flex min-w-52 flex-col gap-0.5 rounded-lg border border-primary/30 bg-accent/60 p-2.5 lg:min-w-0">
                <span className="truncate text-sm font-medium">{draft?.name || "New checklist"}</span>
                <span className="text-[11px] text-muted-foreground">Not saved yet</span>
              </div>
            </li>
          )}
          {list.map((c) => {
            const active = c.id === selected;
            return (
              <li key={c.id}>
                <button
                  onClick={() => choose(c)}
                  aria-current={active ? "true" : undefined}
                  className={cn(
                    "flex w-full min-w-52 flex-col gap-1 rounded-lg border bg-card p-2.5 text-left transition-colors outline-none hover:bg-accent/60 focus-visible:ring-2 focus-visible:ring-ring lg:min-w-0",
                    active && "bg-accent/60 ring-1 ring-primary/25",
                  )}
                >
                  <span className="flex items-center gap-1.5">
                    <span className="min-w-0 flex-1 truncate text-sm font-medium">{c.name}</span>
                    {active && dirty && <span className="size-1.5 shrink-0 rounded-full bg-amber-500" aria-label="Unsaved changes" />}
                    {c.is_default && <Badge variant="default">Default</Badge>}
                  </span>
                  <span className="flex items-center gap-2 text-[11px] text-muted-foreground">
                    <span className="truncate font-mono">{c.slug}</span>
                    <span className="ml-auto shrink-0 tabular-nums">{c.items.length} items</span>
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      </div>

      {!draft ? (
        <EmptyState
          icon={ListChecks}
          title="No checklists yet"
          description="Checklists define what the Progress Reviewer assesses at each stage, and how much each item counts."
          action={
            <Button write onClick={() => choose("new")}>
              <Plus /> Create a checklist
            </Button>
          }
        />
      ) : (
        <form onSubmit={submit} noValidate>
          <Card className="min-w-0 overflow-hidden">
            <div className="grid gap-4 border-b p-5 sm:grid-cols-2">
              <Field label="Name" htmlFor="cl-name" error={showErrors ? errors.name : undefined}>
                <Input
                  id="cl-name"
                  value={draft.name}
                  onChange={(e) => update({ name: e.target.value, ...(draft.slugTouched ? {} : { slug: slugify(e.target.value) }) })}
                  aria-invalid={showErrors && !!errors.name}
                />
              </Field>
              <Field label="Slug" htmlFor="cl-slug" error={showErrors || draft.slugTouched ? errors.slug : undefined} hint="Used in YAML seeds and URLs">
                <Input id="cl-slug" value={draft.slug} onChange={(e) => update({ slug: e.target.value, slugTouched: true })} className="font-mono text-[13px]" aria-invalid={showErrors && !!errors.slug} />
              </Field>
              <Field label="Description" htmlFor="cl-desc" className="sm:col-span-2">
                <Textarea id="cl-desc" rows={2} value={draft.description} onChange={(e) => update({ description: e.target.value })} />
              </Field>
              {draft.id !== null && (
                <p className="text-[11px] text-muted-foreground sm:col-span-2">Last updated {timeAgo(list.find((c) => c.id === draft.id)?.updated_at)}</p>
              )}
            </div>

            <div className="p-5">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-semibold">
                  Items <span className="font-normal text-muted-foreground">({draft.items.length})</span>
                </h2>
                <div
                  className={cn(
                    "flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium whitespace-nowrap tabular-nums",
                    total === 100 ? "bg-emerald-500/12 text-emerald-700 dark:text-emerald-400" : "bg-amber-500/15 text-amber-700 dark:text-amber-400",
                  )}
                  aria-live="polite"
                >
                  {total !== 100 && <AlertTriangle className="size-3.5" />}
                  Total weight {total}
                  {total !== 100 && <span className="hidden font-normal sm:inline">· scores are normalised, but 100 is easier to read</span>}
                </div>
              </div>
              <ol className="grid gap-3">
                {draft.items.map((row, idx) => (
                  <ItemEditor
                    key={row._uid}
                    row={row}
                    index={idx}
                    count={draft.items.length}
                    errors={errors.items[row._uid]}
                    showErrors={showErrors}
                    onChange={(patch) => updateItem(row._uid, patch)}
                    onMove={(dir) => move(idx, dir)}
                    onDelete={() => update({ items: draft.items.filter((i) => i._uid !== row._uid) })}
                  />
                ))}
              </ol>
              <Button type="button" variant="outline" size="sm" className="mt-3" onClick={() => update({ items: [...draft.items, newItem(draft.items)] })}>
                <Plus /> Add item
              </Button>
            </div>

            <div className="sticky bottom-0 flex flex-col gap-3 border-t bg-card/95 px-5 py-3 backdrop-blur sm:flex-row sm:items-center sm:justify-between">
              <div className="text-xs text-muted-foreground">
                {dirty ? (
                  <span className="inline-flex items-center gap-2">
                    <span className="size-2 rounded-full bg-amber-500" aria-hidden /> Unsaved changes
                  </span>
                ) : draft.id === null ? (
                  "New checklist"
                ) : (
                  "All changes saved"
                )}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {draft.id !== null &&
                  (isAdmin ? (
                    <ConfirmDialog
                      trigger={
                        <Button type="button" variant="ghost" size="sm" className="text-destructive hover:text-destructive" loading={remove.isPending}>
                          {!remove.isPending && <Trash2 />} Delete
                        </Button>
                      }
                      title={`Delete “${draft.name}”?`}
                      description="Projects using this checklist will need another one for new reviews. Past reviews are kept."
                      confirmLabel="Delete checklist"
                      onConfirm={() => draft.id !== null && remove.mutate(draft.id)}
                    />
                  ) : (
                    <Tooltip content="Only admins can delete checklists">
                      <span tabIndex={0} className="inline-flex rounded-md">
                        <Button type="button" variant="ghost" size="sm" disabled>
                          <Trash2 /> Delete
                        </Button>
                      </span>
                    </Tooltip>
                  ))}
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  disabled={!dirty || save.isPending}
                  onClick={() => {
                    if (base) setDraft(base);
                    setShowErrors(false);
                  }}
                >
                  <Undo2 /> Discard
                </Button>
                <Button write type="submit" size="sm" loading={save.isPending} disabled={(!dirty && draft.id !== null) || save.isPending}>
                  {!save.isPending && <Save />} {draft.id === null ? "Create checklist" : "Save"}
                </Button>
              </div>
            </div>
          </Card>
        </form>
      )}
    </div>
  );
}
