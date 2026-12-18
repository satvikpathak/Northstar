"use client";

/** List of saved related papers with links, citation counts and a delete button. */

import { BookOpen, ExternalLink, Quote, Trash2 } from "lucide-react";
import { ConfirmDialog } from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { Paper } from "@/lib/types";
import { READ_ONLY_HINT, useReadOnly } from "@/lib/read-only";

export function PaperList({ papers, onDelete }: { papers: Paper[]; onDelete: (p: Paper) => void }) {
  const readOnly = useReadOnly();
  return (
    <ul className="divide-y rounded-xl border bg-card">
      {papers.map((p) => (
        <li key={p.id} className="flex gap-3 p-4">
          <span className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-md bg-muted text-muted-foreground">
            <BookOpen className="size-4" />
          </span>
          <div className="min-w-0 flex-1">
            <a href={p.url} target="_blank" rel="noreferrer noopener" className="group inline-flex items-start gap-1 text-sm leading-snug font-medium hover:text-primary">
              {p.title}
              <ExternalLink className="mt-0.5 size-3 shrink-0 opacity-50 group-hover:opacity-100" />
            </a>
            <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
              {p.year && <span className="font-medium text-foreground tabular-nums">{p.year}</span>}
              {p.venue && <Badge variant="outline">{p.venue}</Badge>}
              {p.authors && <span className="truncate">{p.authors}</span>}
              {p.cited_by != null && (
                <span className="inline-flex items-center gap-1 tabular-nums">
                  <Quote className="size-3" /> {p.cited_by.toLocaleString()} citations
                </span>
              )}
            </div>
            {p.relevance && (
              <p className="mt-2 text-[13px] leading-relaxed">
                <span className="font-medium">Relevance: </span>
                {p.relevance}
              </p>
            )}
            {p.summary && <p className="mt-1 text-[13px] leading-relaxed text-muted-foreground">{p.summary}</p>}
          </div>
          <ConfirmDialog
            title="Remove this paper?"
            description={`"${p.title}" will be removed from the project's literature list.`}
            confirmLabel="Remove"
            onConfirm={() => onDelete(p)}
            trigger={
              <Button title={readOnly ? READ_ONLY_HINT : undefined} disabled={readOnly} size="icon-sm" variant="ghost" className="shrink-0 text-muted-foreground" aria-label={`Remove ${p.title}`}>
                <Trash2 />
              </Button>
            }
          />
        </li>
      ))}
    </ul>
  );
}
