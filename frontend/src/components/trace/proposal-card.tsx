"use client";

/** Card for a scope or plan proposal shown in a trace, with accept and reject (useProposalDecision). */

import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarRange, Check, PencilLine, Target, X } from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { qk } from "@/lib/queries";
import { cn } from "@/lib/utils";

/** Invalidate everything a proposal decision can change. */
export function useProposalDecision(projectId: string) {
  const qc = useQueryClient();
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["project", String(projectId)] });
    qc.invalidateQueries({ queryKey: qk.projects });
  };
  const accept = useMutation({
    mutationFn: ({ id, payload }: { id: number; payload?: unknown }) => api.proposals.accept(projectId, id, payload),
    onSuccess: () => {
      toast.success("Proposal accepted", { description: "The change has been applied to your project." });
      refresh();
    },
    onError: (e) => toast.error("Could not accept proposal", { description: e.message }),
  });
  const reject = useMutation({
    mutationFn: (id: number) => api.proposals.reject(projectId, id),
    onSuccess: () => {
      toast("Proposal rejected");
      refresh();
    },
    onError: (e) => toast.error("Could not reject proposal", { description: e.message }),
  });
  return { accept, reject };
}

export function ProposalCard({
  projectId,
  proposalId,
  kind,
  title,
  className,
}: {
  projectId: string;
  proposalId: number;
  kind: "scope" | "plan";
  title: string;
  className?: string;
}) {
  const proposals = useQuery({ queryKey: qk.proposals(projectId), queryFn: () => api.proposals.list(projectId) });
  const current = proposals.data?.find((p) => p.id === proposalId);
  const status = current?.status ?? "draft";
  const { accept, reject } = useProposalDecision(projectId);
  const Icon = kind === "scope" ? Target : CalendarRange;
  const tab = kind === "scope" ? "scope" : "plan";

  return (
    <div className={cn("rounded-lg border bg-card p-3 shadow-xs", status === "draft" && "border-primary/30 ring-1 ring-primary/10", className)}>
      <div className="flex items-start gap-3">
        <span className="grid size-8 shrink-0 place-items-center rounded-md bg-primary/10 text-primary">
          <Icon className="size-4" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] font-medium tracking-wide text-muted-foreground uppercase">{kind} proposal #{proposalId}</span>
            {status === "draft" && <Badge variant="info">Needs your approval</Badge>}
            {status === "accepted" && (
              <Badge variant="success">
                <Check /> Accepted
              </Badge>
            )}
            {status === "rejected" && <Badge variant="secondary">Rejected</Badge>}
          </div>
          <p className="mt-0.5 text-sm font-medium">{title}</p>
          {status === "draft" && (
            <div className="mt-3 flex flex-wrap gap-2">
              <Button write size="xs" variant="success" loading={accept.isPending} disabled={reject.isPending} onClick={() => accept.mutate({ id: proposalId })}>
                <Check /> Accept
              </Button>
              <Button size="xs" variant="outline" asChild>
                <Link prefetch={false} href={`/projects/${projectId}/${tab}?proposal=${proposalId}`}>
                  <PencilLine /> Review &amp; edit
                </Link>
              </Button>
              <Button write size="xs" variant="ghost" loading={reject.isPending} disabled={accept.isPending} onClick={() => reject.mutate(proposalId)}>
                <X /> Reject
              </Button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
