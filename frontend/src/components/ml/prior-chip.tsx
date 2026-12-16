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

/** The local pre-classifier's signal for one checklist item, shown next to the reviewer's verdict. */
export function PriorChip({ prior }: { prior?: ChecklistPrior | null }) {
  if (!prior || !LABELS[prior.label]) return null;
  const l = LABELS[prior.label];
  return (
    <Tooltip
      content={`Local model, no LLM: signal ${prior.signal.toFixed(2)} = half best-passage similarity (${prior.similarity.toFixed(2)}) + half keyword coverage (${prior.coverage.toFixed(2)}).${prior.best_marker ? ` Best match ${prior.best_marker}.` : ""}`}
    >
      <Badge variant={l.variant} className="opacity-80" tabIndex={0}>
        <Cpu /> {l.text}
      </Badge>
    </Tooltip>
  );
}
