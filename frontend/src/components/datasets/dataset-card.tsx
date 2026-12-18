"use client";

/** One dataset candidate: source, link check, ML fit score with its breakdown, and status actions. */

import { BadgeCheck, CircleHelp, CircleX, ExternalLink, Scale, HardDrive, Layers, RotateCcw, Star, Trash2, X } from "lucide-react";
import { ConfirmDialog } from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Tooltip } from "@/components/ui/tooltip";
import { ScoreBreakdownContent } from "@/components/ml/score-breakdown";
import type { ScoreBreakdown } from "@/lib/ml";
import type { DatasetCandidate, DatasetStatus } from "@/lib/types";
import { cn, timeAgo } from "@/lib/utils";
import { READ_ONLY_HINT, useReadOnly } from "@/lib/read-only";

const SOURCES: Record<string, { label: string; className: string }> = {
  huggingface: { label: "Hugging Face", className: "bg-yellow-400/15 text-yellow-700 dark:text-yellow-300" },
  kaggle: { label: "Kaggle", className: "bg-sky-500/12 text-sky-700 dark:text-sky-400" },
  uci: { label: "UCI", className: "bg-indigo-500/12 text-indigo-700 dark:text-indigo-400" },
  zenodo: { label: "Zenodo", className: "bg-blue-500/12 text-blue-700 dark:text-blue-400" },
  web: { label: "Web", className: "bg-zinc-500/12 text-zinc-700 dark:text-zinc-300" },
  other: { label: "Other", className: "bg-zinc-500/12 text-zinc-700 dark:text-zinc-300" },
};

export function fitTone(score: number) {
  return score >= 75 ? "bg-emerald-500" : score >= 50 ? "bg-amber-500" : "bg-red-500";
}

function LinkStatus({ ok, verifiedAt }: { ok: boolean | null; verifiedAt: string | null }) {
  if (ok === true)
    return (
      <Tooltip content={verifiedAt ? `Link verified ${timeAgo(verifiedAt)}` : "Link verified"}>
        <span className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-600 dark:text-emerald-400" tabIndex={0}>
          <BadgeCheck className="size-3.5" /> Verified
        </span>
      </Tooltip>
    );
  if (ok === false)
    return (
      <Tooltip content={verifiedAt ? `Link failed ${timeAgo(verifiedAt)}` : "Link failed"}>
        <span className="inline-flex items-center gap-1 text-[11px] font-medium text-red-600 dark:text-red-400" tabIndex={0}>
          <CircleX className="size-3.5" /> Broken link
        </span>
      </Tooltip>
    );
  return (
    <span className="inline-flex items-center gap-1 text-[11px] text-muted-foreground">
      <CircleHelp className="size-3.5" /> Not checked
    </span>
  );
}

export function DatasetCard({
  ds,
  onStatus,
  onDelete,
  pending,
  breakdown,
}: {
  ds: DatasetCandidate;
  onStatus: (s: DatasetStatus) => void;
  onDelete: () => void;
  pending: boolean;
  breakdown?: ScoreBreakdown;
}) {
  const readOnly = useReadOnly();
  const src = SOURCES[ds.source] ?? { label: ds.source, className: SOURCES.other.className };
  const estimate = ds.score_source === "agent_estimate";
  return (
    <Card className={cn("flex flex-col gap-3 p-4", ds.status === "shortlisted" && "border-emerald-500/40", ds.status === "rejected" && "opacity-70")}>
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
            <span className={cn("rounded-full px-2 py-0.5 text-[11px] font-medium", src.className)}>{src.label}</span>
            {ds.status === "shortlisted" && (
              <Badge variant="success">
                <Star className="fill-current" /> Shortlisted
              </Badge>
            )}
            {ds.status === "rejected" && <Badge variant="secondary">Rejected</Badge>}
            <LinkStatus ok={ds.link_ok} verifiedAt={ds.verified_at} />
          </div>
          <a
            href={ds.url}
            target="_blank"
            rel="noreferrer noopener"
            className="group inline-flex items-start gap-1 text-[15px] leading-snug font-semibold tracking-tight hover:text-primary"
          >
            {ds.name}
            <ExternalLink className="mt-1 size-3.5 shrink-0 opacity-50 group-hover:opacity-100" />
          </a>
        </div>
        {breakdown && !estimate ? (
          <Tooltip content={<ScoreBreakdownContent b={breakdown} />} side="left">
            <div className="shrink-0 cursor-help text-right" aria-label={`Fit score ${ds.fit_score} out of 100, hybrid ML score`} tabIndex={0} data-testid="fit-score">
              <div className="text-xl font-semibold tabular-nums">{ds.fit_score}</div>
              <div className="text-[10px] text-muted-foreground uppercase underline decoration-dotted">fit</div>
            </div>
          </Tooltip>
        ) : (
          <div
            className="shrink-0 text-right"
            aria-label={`Fit score ${ds.fit_score} out of 100${estimate ? ", the agent's estimate: no ML score yet" : ""}`}
            title={estimate ? "The Dataset Scout's own estimate: the ML model has not scored this dataset (model not loaded or rescoring failed)." : undefined}
          >
            <div className="text-xl font-semibold tabular-nums">{ds.fit_score}</div>
            <div className="text-[10px] text-muted-foreground uppercase">{estimate ? "agent estimate" : "fit"}</div>
          </div>
        )}
      </div>
      <div className="h-1 w-full overflow-hidden rounded-full bg-muted" aria-hidden>
        <div className={cn("h-full rounded-full", fitTone(ds.fit_score))} style={{ width: `${ds.fit_score}%` }} />
      </div>
      <dl className="grid grid-cols-1 gap-1.5 text-xs text-muted-foreground sm:grid-cols-3">
        <div className="flex min-w-0 items-center gap-1.5" title="Licence">
          <Scale className="size-3.5 shrink-0" />
          <dt className="sr-only">Licence</dt>
          <dd className="truncate">{ds.license || "unknown"}</dd>
        </div>
        <div className="flex min-w-0 items-center gap-1.5" title="Size">
          <HardDrive className="size-3.5 shrink-0" />
          <dt className="sr-only">Size</dt>
          <dd className="truncate">{ds.size || "-"}</dd>
        </div>
        <div className="flex min-w-0 items-center gap-1.5" title="Modality">
          <Layers className="size-3.5 shrink-0" />
          <dt className="sr-only">Modality</dt>
          <dd className="truncate">{ds.modality || "-"}</dd>
        </div>
      </dl>
      {ds.description && <p className="text-[13px] leading-relaxed text-muted-foreground">{ds.description}</p>}
      {ds.rationale && (
        <p className="rounded-md border-l-2 border-emerald-500/50 bg-muted/40 px-3 py-2 text-[13px] leading-relaxed">
          <span className="font-medium">Why it fits: </span>
          {ds.rationale}
        </p>
      )}
      <div className="mt-auto flex flex-wrap items-center gap-2 border-t pt-3">
        {ds.status !== "shortlisted" && (
          <Button write size="xs" variant="outline" disabled={pending} onClick={() => onStatus("shortlisted")}>
            <Star /> Shortlist
          </Button>
        )}
        {ds.status !== "rejected" && (
          <Button write size="xs" variant="ghost" disabled={pending} onClick={() => onStatus("rejected")}>
            <X /> Reject
          </Button>
        )}
        {ds.status !== "suggested" && (
          <Button write size="xs" variant="ghost" disabled={pending} onClick={() => onStatus("suggested")}>
            <RotateCcw /> Restore
          </Button>
        )}
        <ConfirmDialog
          title="Delete this dataset?"
          description={`"${ds.name}" will be removed from the project. The Dataset Scout may suggest it again later.`}
          confirmLabel="Delete"
          onConfirm={onDelete}
          trigger={
            <Button title={readOnly ? READ_ONLY_HINT : undefined} disabled={readOnly || pending} size="icon-sm" variant="ghost" className="ml-auto text-muted-foreground" aria-label={`Delete ${ds.name}`}>
              <Trash2 />
            </Button>
          }
        />
      </div>
    </Card>
  );
}
