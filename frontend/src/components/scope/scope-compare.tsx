/** Field-by-field comparison of two scopes, side by side or as one unified diff. */

import { ArrowRight } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { Risk, ScopeFields } from "@/lib/types";
import { cn } from "@/lib/utils";
import { diffSeq, ListDiff, listChanged, TextDiff } from "./diff";
import { LevelChip } from "./scope-document";

const SECTIONS = [
  ["objectives", "Objectives"],
  ["in_scope", "In scope"],
  ["out_of_scope", "Out of scope"],
  ["deliverables", "Deliverables"],
  ["success_metrics", "Success metrics"],
] as const;

const riskKey = (r: Risk) => `${r.risk}|${r.likelihood}|${r.impact}|${r.mitigation}`.toLowerCase();

function RiskDiff({ before, after }: { before: Risk[]; after: Risk[] }) {
  const ops = diffSeq(before, after, (a, b) => riskKey(a) === riskKey(b));
  if (!ops.length) return <p className="text-sm text-muted-foreground">None</p>;
  return (
    <ul className="grid gap-1.5">
      {ops.map((op, i) => (
        <li
          key={i}
          className={cn(
            "rounded-md border px-2.5 py-2 text-sm",
            op.type === "add" && "border-emerald-500/30 bg-emerald-500/8",
            op.type === "del" && "border-red-500/30 bg-red-500/8 opacity-80",
          )}
        >
          <div className="flex flex-wrap items-center gap-1.5">
            {op.type !== "same" && <Badge variant={op.type === "add" ? "success" : "danger"}>{op.type === "add" ? "Added" : "Removed"}</Badge>}
            <span className={cn("font-medium", op.type === "del" && "line-through")}>{op.value.risk}</span>
            <LevelChip level={op.value.likelihood} />
            <LevelChip level={op.value.impact} />
          </div>
          {op.value.mitigation && <p className="mt-1 text-xs text-muted-foreground">{op.value.mitigation}</p>}
        </li>
      ))}
    </ul>
  );
}

function Row({ title, changed, children }: { title: string; changed: boolean; children: React.ReactNode }) {
  return (
    <section className="grid gap-2 border-b py-4 last:border-0">
      <div className="flex items-center gap-2">
        <h4 className="text-[13px] font-semibold">{title}</h4>
        {changed ? <Badge variant="info">Changed</Badge> : <span className="text-[11px] text-muted-foreground">No change</span>}
      </div>
      {children}
    </section>
  );
}

function PlainList({ items }: { items: string[] }) {
  if (!items.length) return <p className="text-sm text-muted-foreground">None</p>;
  return (
    <ul className="grid gap-1">
      {items.map((x, i) => (
        <li key={i} className="flex gap-2 px-2 py-1 text-sm text-muted-foreground">
          <span aria-hidden className="w-3 shrink-0 font-mono text-xs leading-5">·</span>
          {x}
        </li>
      ))}
    </ul>
  );
}

/**
 * Compare two scopes. `sideBySide` shows the "before" column plainly next to a highlighted "after";
 * otherwise a single unified diff is shown.
 */
export function ScopeCompare({
  before,
  after,
  sideBySide,
  labels = ["Current", "Proposed"],
}: {
  before: ScopeFields;
  after: ScopeFields;
  sideBySide?: boolean;
  labels?: [string, string];
}) {
  const two = (left: React.ReactNode, right: React.ReactNode) =>
    sideBySide ? (
      <div className="grid gap-3 md:grid-cols-2">
        <div className="min-w-0 rounded-lg bg-muted/40 p-2">
          <p className="mb-1 px-2 text-[10px] font-medium tracking-wide text-muted-foreground uppercase md:hidden">{labels[0]}</p>
          {left}
        </div>
        <div className="min-w-0 rounded-lg border p-2">
          <p className="mb-1 px-2 text-[10px] font-medium tracking-wide text-muted-foreground uppercase md:hidden">{labels[1]}</p>
          {right}
        </div>
      </div>
    ) : (
      right
    );

  const feasChanged = before.feasibility_score !== after.feasibility_score || before.feasibility_notes !== after.feasibility_notes;
  return (
    <div>
      {sideBySide && (
        <div className="hidden gap-3 pb-1 text-[11px] font-medium tracking-wide text-muted-foreground uppercase md:grid md:grid-cols-2">
          <span className="px-2">{labels[0]}</span>
          <span className="px-2">{labels[1]} · changes highlighted</span>
        </div>
      )}
      <Row title="Problem statement" changed={before.problem_statement.trim() !== after.problem_statement.trim()}>
        {two(
          <p className="px-2 py-1 text-sm leading-relaxed text-muted-foreground">{before.problem_statement}</p>,
          <TextDiff before={before.problem_statement} after={after.problem_statement} className="px-2 py-1" />,
        )}
      </Row>
      {SECTIONS.map(([k, title]) => (
        <Row key={k} title={title} changed={listChanged(before[k] ?? [], after[k] ?? [])}>
          {two(<PlainList items={before[k] ?? []} />, <ListDiff before={before[k] ?? []} after={after[k] ?? []} />)}
        </Row>
      ))}
      <Row title="Risks" changed={diffSeq(before.risks, after.risks, (a, b) => riskKey(a) === riskKey(b)).some((o) => o.type !== "same")}>
        {two(<RiskDiff before={before.risks} after={before.risks} />, <RiskDiff before={before.risks} after={after.risks} />)}
      </Row>
      <Row title="Feasibility" changed={feasChanged}>
        <div className="flex flex-wrap items-center gap-2 px-2 text-sm">
          <span className="font-semibold tabular-nums">{before.feasibility_score}</span>
          <ArrowRight className="size-3.5 text-muted-foreground" />
          <span
            className={cn(
              "font-semibold tabular-nums",
              after.feasibility_score > before.feasibility_score && "text-emerald-600 dark:text-emerald-400",
              after.feasibility_score < before.feasibility_score && "text-red-600 dark:text-red-400",
            )}
          >
            {after.feasibility_score}
          </span>
          <span className="text-muted-foreground">/ 100</span>
        </div>
        {after.feasibility_notes && <TextDiff before={before.feasibility_notes} after={after.feasibility_notes} className="px-2 text-muted-foreground" />}
      </Row>
    </div>
  );
}
