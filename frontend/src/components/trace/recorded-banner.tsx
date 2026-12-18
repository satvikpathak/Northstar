/** The label on a replayed run in demo mode: it is a recording of a real run, not a live answer. */

import Link from "next/link";
import { History } from "lucide-react";
import { agentMeta } from "@/lib/agents";
import { useReadOnly } from "@/lib/read-only";
import type { RecordedInfo } from "@/lib/types";

function shortDate(iso: string): string {
  const d = new Date(iso.replace(" ", "T") + (/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? "" : "Z"));
  return Number.isNaN(d.getTime()) ? iso.slice(0, 10) : d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

export function RecordedBanner({ info, className }: { info: RecordedInfo; className?: string }) {
  const readOnly = useReadOnly();
  const question = info.question.length > 180 ? `${info.question.slice(0, 177)}…` : info.question;
  return (
    <div role="note" className={`rounded-lg border border-warning/40 bg-warning/10 p-3 text-xs ${className ?? ""}`}>
      <p className="flex items-center gap-1.5 font-semibold text-foreground">
        <History className="size-3.5" aria-hidden /> {info.label}
      </p>
      <p className="mt-1 text-muted-foreground">
        A real {agentMeta(info.agent).name} run on <span className="font-mono">{info.model}</span>, recorded {shortDate(info.recorded_at)} on the sample
        project &ldquo;{info.project_title}&rdquo; (it cost ${info.original_cost_usd.toFixed(2)} then; this replay costs nothing).
      </p>
      <p className="mt-1 text-muted-foreground">Recorded question: &ldquo;{question}&rdquo;</p>
      {readOnly ? (
        <p className="mt-1 text-muted-foreground">
          This is the read-only demo: you are seeing a real run of the same agent. Nothing was changed and nothing was charged. Sign up free to run
          the agents live on your own project.
        </p>
      ) : (
        <p className="mt-1 text-muted-foreground">
          {info.note}{" "}
          <Link href="/settings#ai-key" className="font-medium text-foreground underline underline-offset-2">
            Add your key
          </Link>
        </p>
      )}
      {info.redactions_note && <p className="mt-1 text-[11px] text-muted-foreground/80">{info.redactions_note}</p>}
    </div>
  );
}
