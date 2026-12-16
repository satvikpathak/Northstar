"use client";

/** Form that edits every scope field; lists are one item per line. */

import * as React from "react";
import { Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Field, Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import type { Risk, ScopeFields } from "@/lib/types";
import { clamp } from "@/lib/utils";

const LIST_FIELDS = [
  ["objectives", "Objectives"],
  ["in_scope", "In scope"],
  ["out_of_scope", "Out of scope"],
  ["deliverables", "Deliverables"],
  ["success_metrics", "Success metrics"],
] as const;

type ListKey = (typeof LIST_FIELDS)[number][0];
const LEVELS = ["low", "medium", "high"];

interface Draft {
  problem_statement: string;
  lists: Record<ListKey, string>;
  risks: Risk[];
  feasibility_score: string;
  feasibility_notes: string;
}

function toDraft(s: ScopeFields): Draft {
  return {
    problem_statement: s.problem_statement,
    lists: Object.fromEntries(LIST_FIELDS.map(([k]) => [k, (s[k] ?? []).join("\n")])) as Record<ListKey, string>,
    risks: (s.risks ?? []).map((r) => ({ ...r })),
    feasibility_score: String(s.feasibility_score ?? 0),
    feasibility_notes: s.feasibility_notes ?? "",
  };
}

function fromDraft(d: Draft): ScopeFields {
  const lines = (v: string) =>
    v
      .split("\n")
      .map((x) => x.replace(/^\s*[-*•]\s*/, "").trim())
      .filter(Boolean);
  return {
    problem_statement: d.problem_statement.trim(),
    objectives: lines(d.lists.objectives),
    in_scope: lines(d.lists.in_scope),
    out_of_scope: lines(d.lists.out_of_scope),
    deliverables: lines(d.lists.deliverables),
    success_metrics: lines(d.lists.success_metrics),
    risks: d.risks.filter((r) => r.risk.trim()).map((r) => ({ ...r, risk: r.risk.trim(), mitigation: r.mitigation.trim() })),
    feasibility_score: clamp(Math.round(Number(d.feasibility_score) || 0), 0, 100),
    feasibility_notes: d.feasibility_notes.trim(),
  };
}

const LevelSelect = ({ value, onChange, label }: { value: string; onChange: (v: string) => void; label: string }) => (
  <Select value={LEVELS.includes(value.toLowerCase()) ? value.toLowerCase() : undefined} onValueChange={onChange}>
    <SelectTrigger aria-label={label} className="h-8 capitalize">
      <SelectValue placeholder={label} />
    </SelectTrigger>
    <SelectContent>
      {LEVELS.map((l) => (
        <SelectItem key={l} value={l} className="capitalize">
          {l}
        </SelectItem>
      ))}
    </SelectContent>
  </Select>
);

/** Edits every scope field. Lists are one item per line. */
export function ScopeEditor({
  initial,
  submitLabel,
  pending,
  onSubmit,
  onCancel,
  idPrefix = "scope",
}: {
  initial: ScopeFields;
  submitLabel: string;
  pending?: boolean;
  onSubmit: (fields: ScopeFields) => void;
  onCancel: () => void;
  idPrefix?: string;
}) {
  const [draft, setDraft] = React.useState<Draft>(() => toDraft(initial));
  const [touched, setTouched] = React.useState(false);
  const problemError = touched && draft.problem_statement.trim().length < 20 ? "Write at least a sentence for the problem statement" : null;
  const setRisk = (i: number, patch: Partial<Risk>) => setDraft((d) => ({ ...d, risks: d.risks.map((r, j) => (j === i ? { ...r, ...patch } : r)) }));

  return (
    <form
      className="grid gap-5"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        setTouched(true);
        if (draft.problem_statement.trim().length < 20) return;
        onSubmit(fromDraft(draft));
      }}
    >
      <Field label="Problem statement" htmlFor={`${idPrefix}-problem`} error={problemError}>
        <Textarea
          id={`${idPrefix}-problem`}
          rows={4}
          value={draft.problem_statement}
          aria-invalid={!!problemError}
          onChange={(e) => setDraft((d) => ({ ...d, problem_statement: e.target.value }))}
        />
      </Field>
      <div className="grid gap-4 md:grid-cols-2">
        {LIST_FIELDS.map(([k, label]) => (
          <Field key={k} label={label} htmlFor={`${idPrefix}-${k}`} hint="One item per line" className={k === "objectives" ? "md:col-span-2" : undefined}>
            <Textarea
              id={`${idPrefix}-${k}`}
              rows={k === "objectives" ? 4 : 3}
              value={draft.lists[k]}
              onChange={(e) => setDraft((d) => ({ ...d, lists: { ...d.lists, [k]: e.target.value } }))}
            />
          </Field>
        ))}
      </div>
      <div className="grid gap-2">
        <div className="flex items-center justify-between">
          <Label>Risks</Label>
          <Button
            type="button"
            size="xs"
            variant="outline"
            onClick={() => setDraft((d) => ({ ...d, risks: [...d.risks, { risk: "", likelihood: "medium", impact: "medium", mitigation: "" }] }))}
          >
            <Plus /> Add risk
          </Button>
        </div>
        {draft.risks.length === 0 && <p className="text-xs text-muted-foreground">No risks. Add the ones that could stop you finishing.</p>}
        {draft.risks.map((r, i) => (
          <div key={i} className="grid gap-2 rounded-lg border bg-muted/30 p-2.5 sm:grid-cols-[1fr_110px_110px_auto]">
            <Input aria-label={`Risk ${i + 1}`} placeholder="Risk" value={r.risk} onChange={(e) => setRisk(i, { risk: e.target.value })} className="h-8" />
            <LevelSelect label="Likelihood" value={r.likelihood} onChange={(v) => setRisk(i, { likelihood: v })} />
            <LevelSelect label="Impact" value={r.impact} onChange={(v) => setRisk(i, { impact: v })} />
            <Button
              type="button"
              size="icon-sm"
              variant="ghost"
              aria-label={`Remove risk ${i + 1}`}
              onClick={() => setDraft((d) => ({ ...d, risks: d.risks.filter((_, j) => j !== i) }))}
            >
              <Trash2 />
            </Button>
            <Input
              aria-label={`Mitigation for risk ${i + 1}`}
              placeholder="Mitigation"
              value={r.mitigation}
              onChange={(e) => setRisk(i, { mitigation: e.target.value })}
              className="h-8 sm:col-span-4"
            />
          </div>
        ))}
      </div>
      <div className="grid gap-4 sm:grid-cols-[160px_1fr]">
        <Field label="Feasibility (0-100)" htmlFor={`${idPrefix}-feas`}>
          <Input
            id={`${idPrefix}-feas`}
            type="number"
            min={0}
            max={100}
            value={draft.feasibility_score}
            onChange={(e) => setDraft((d) => ({ ...d, feasibility_score: e.target.value }))}
          />
        </Field>
        <Field label="Feasibility notes" htmlFor={`${idPrefix}-feas-notes`}>
          <Textarea
            id={`${idPrefix}-feas-notes`}
            rows={2}
            value={draft.feasibility_notes}
            onChange={(e) => setDraft((d) => ({ ...d, feasibility_notes: e.target.value }))}
          />
        </Field>
      </div>
      <div className="flex flex-col-reverse gap-2 border-t pt-4 sm:flex-row sm:justify-end">
        <Button type="button" variant="outline" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" loading={pending}>
          {submitLabel}
        </Button>
      </div>
    </form>
  );
}
