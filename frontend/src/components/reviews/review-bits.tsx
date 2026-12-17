/** Small review helpers: checklist item status chip, score-to-colour verdict and the review stages. */

import { CircleCheck, CircleDashed, CircleMinus, CircleX } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { Review, ReviewItemStatus } from "@/lib/types";

const ITEM_STATUS = {
  met: { label: "Met", variant: "success", icon: CircleCheck },
  partial: { label: "Partial", variant: "warning", icon: CircleMinus },
  missing: { label: "Missing", variant: "danger", icon: CircleX },
  na: { label: "N/A", variant: "secondary", icon: CircleDashed },
} as const;

export function ItemStatusChip({ status }: { status: ReviewItemStatus | string }) {
  const s = ITEM_STATUS[status as ReviewItemStatus] ?? ITEM_STATUS.na;
  const Icon = s.icon;
  return (
    <Badge variant={s.variant}>
      <Icon /> {s.label}
    </Badge>
  );
}

export function verdictVariant(score: number): "success" | "warning" | "danger" {
  if (score >= 75) return "success";
  if (score >= 50) return "warning";
  return "danger";
}

type ReviewOutcomeInput = Pick<Review, "status" | "overall_score" | "verdict">;

/**
 * What a review's header and empty lists show. Only a finished review has a score, a verdict, strengths and next
 * actions; a failed or running one shows its status instead of a 0 score, "Reviewed" or "Nothing to do. Nice work."
 */
export function reviewOutcome(r: ReviewOutcomeInput): {
  score: number | null;
  label: string;
  variant: "success" | "warning" | "danger" | "info";
  noStrengths: string;
  noNextActions: string;
} {
  if (r.status === "done") {
    return {
      score: r.overall_score,
      label: r.verdict || "Reviewed",
      variant: verdictVariant(r.overall_score),
      noStrengths: "No strengths recorded.",
      noNextActions: "Nothing to do. Nice work.",
    };
  }
  const failed = r.status === "failed";
  return {
    score: null,
    label: failed ? "Failed" : "Running",
    variant: failed ? "danger" : "info",
    noStrengths: failed ? "The reviewer stopped before writing strengths." : "Not written yet.",
    noNextActions: failed ? "The reviewer stopped before writing next actions." : "Not written yet.",
  };
}

export const STAGES = ["proposal", "midterm", "final", "any"] as const;
