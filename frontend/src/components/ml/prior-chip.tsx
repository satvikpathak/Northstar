"use client";

import { Cpu } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Tooltip } from "@/components/ui/tooltip";
import type { ChecklistPrior } from "@/lib/ml";

const LABELS: Record<ChecklistPrior["label"], { text: string; variant: "success" | "warning" | "danger" }> = {
  likely_met: { text: "ML prior: likely met", variant: "success" },
  unclear: { text: "ML prior: unclear", variant: "warning" },
  likely_missing: { text: "ML prior: likely missing", variant: "danger" },
};

const fmt = (n: number) => n.toFixed(2);

/** The formula the API reports for this prior (the configured variant and weights), never an assumed one. */
export function priorFormula(prior: ChecklistPrior): string {
  const sim = `best-passage similarity (${fmt(prior.similarity)})`;
  const cov = `keyword coverage (${fmt(prior.coverage)})`;
  const w = prior.weights;
  if (!w) return `signal ${fmt(prior.signal)}; similarity ${fmt(prior.similarity)}, keyword coverage ${fmt(prior.coverage)} (formula not recorded for this review).`;
  const terms = [
    w.similarity ? `${w.similarity === 1 ? "" : `${fmt(w.similarity)} x `}${sim}` : null,
    w.coverage ? `${w.coverage === 1 ? "" : `${fmt(w.coverage)} x `}${cov}` : null,
  ].filter(Boolean);
  const mode = prior.variant ? ` (ML_PRIOR_SIGNAL=${prior.variant})` : "";
  const cuts =
    prior.met_at != null && prior.missing_below != null
      ? ` Likely met at ${fmt(prior.met_at)} or above, likely missing below ${fmt(prior.missing_below)}.`
      : "";
  return `signal ${fmt(prior.signal)} = ${terms.join(" + ") || "0"}${mode}.${cuts}`;
}

/** The local pre-classifier's signal for one checklist item, shown next to the reviewer's verdict. */
export function PriorChip({ prior }: { prior?: ChecklistPrior | null }) {
  if (!prior || !LABELS[prior.label]) return null;
  const l = LABELS[prior.label];
  return (
    <Tooltip content={`Local model, no LLM: ${priorFormula(prior)}${prior.best_marker ? ` Best match ${prior.best_marker}.` : ""}`}>
      <Badge variant={l.variant} className="opacity-80" tabIndex={0}>
        <Cpu /> {l.text}
      </Badge>
    </Tooltip>
  );
}
