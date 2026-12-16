/** Small review helpers: checklist item status chip, score-to-colour verdict and the review stages. */

import { CircleCheck, CircleDashed, CircleMinus, CircleX } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { ReviewItemStatus } from "@/lib/types";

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

export const STAGES = ["proposal", "midterm", "final", "any"] as const;
