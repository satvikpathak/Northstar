"use client";

/** Review of a Scope Refiner proposal: compare, edit, accept or reject. */

import * as React from "react";
import Link from "next/link";
import { Check, ExternalLink, PencilLine, Target, X } from "lucide-react";
import { useProposalDecision } from "@/components/trace/proposal-card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import type { ScopeFields, ScopeProposal } from "@/lib/types";
import { cn, timeAgo } from "@/lib/utils";
import { ScopeCompare } from "./scope-compare";
import { ScopeEditor } from "./scope-editor";

const EMPTY: ScopeFields = {
  problem_statement: "",
  objectives: [],
  in_scope: [],
  out_of_scope: [],
  deliverables: [],
  success_metrics: [],
  risks: [],
  feasibility_score: 0,
  feasibility_notes: "",
};

/** Side-by-side review of a draft scope proposal: accept, edit then accept, or reject. */
export function ScopeProposalReview({
  projectId,
  proposal,
  current,
  highlighted,
}: {
  projectId: string;
  proposal: ScopeProposal;
  current: ScopeFields | null;
  highlighted?: boolean;
}) {
  const [editing, setEditing] = React.useState(false);
  const { accept, reject } = useProposalDecision(projectId);
  const ref = React.useRef<HTMLDivElement>(null);
  const busy = accept.isPending || reject.isPending;

  React.useEffect(() => {
    if (highlighted) {
      ref.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      ref.current?.focus({ preventScroll: true });
    }
  }, [highlighted]);

  return (
    <div ref={ref} tabIndex={-1} id={`proposal-${proposal.id}`} className="scroll-mt-20 rounded-xl outline-none">
      <Card className={cn("border-primary/30", highlighted && "ring-2 ring-primary/30")}>
        <CardHeader className="gap-3 border-b pb-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="flex min-w-0 gap-3">
            <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-sky-500/10 text-sky-600 dark:text-sky-400">
              <Target className="size-4" />
            </span>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-1.5">
                <Badge variant="info">Scope proposal #{proposal.id}</Badge>
                <span className="text-xs text-muted-foreground">{timeAgo(proposal.created_at)}</span>
                {proposal.run_id && (
                  <Link prefetch={false} href={`/runs/${proposal.run_id}`} className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground">
                    How it was made <ExternalLink className="size-3" />
                  </Link>
                )}
              </div>
              <h3 className="mt-1 text-sm font-semibold">{proposal.title}</h3>
            </div>
          </div>
          {!editing && (
            <div className="flex flex-wrap gap-2">
              <Button write size="sm" variant="success" loading={accept.isPending} disabled={busy} onClick={() => accept.mutate({ id: proposal.id })}>
                <Check /> Accept
              </Button>
              <Button write size="sm" variant="outline" disabled={busy} onClick={() => setEditing(true)}>
                <PencilLine /> Edit
              </Button>
              <Button write size="sm" variant="ghost" loading={reject.isPending} disabled={busy} onClick={() => reject.mutate(proposal.id)}>
                <X /> Reject
              </Button>
            </div>
          )}
        </CardHeader>
        <CardContent className="pt-2">
          {editing ? (
            <div className="pt-3">
              <p className="mb-4 text-[13px] text-muted-foreground">Adjust the proposal, then accept your edited version.</p>
              <ScopeEditor
                idPrefix={`proposal-${proposal.id}`}
                initial={proposal.payload}
                submitLabel="Accept edited version"
                pending={accept.isPending}
                onCancel={() => setEditing(false)}
                onSubmit={(payload) => accept.mutate({ id: proposal.id, payload }, { onSuccess: () => setEditing(false) })}
              />
            </div>
          ) : (
            <ScopeCompare before={current ?? EMPTY} after={proposal.payload} sideBySide labels={[current ? "Current" : "No scope yet", "Proposed"]} />
          )}
        </CardContent>
      </Card>
    </div>
  );
}
