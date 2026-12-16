"use client";

/** Tooltip body that explains a dataset's hybrid reranker score. */

import type { ScoreBreakdown } from "@/lib/ml";

const fmt = (x: number | null | undefined) => (x == null ? "n/a" : x.toFixed(2));

/** Tooltip body explaining a hybrid reranker score. */
export function ScoreBreakdownContent({ b }: { b: ScoreBreakdown }) {
  const parts = Object.entries(b.prior_parts ?? {});
  return (
    <div className="grid gap-1 py-0.5 text-left">
      <p className="font-semibold">Hybrid fit score {b.fit_score}</p>
      <p>
        {fmt(b.weights.semantic)} x semantic {fmt(b.semantic)} (cosine {fmt(b.cosine)})
      </p>
      <p>
        + {fmt(b.weights.bm25)} x BM25 {fmt(b.bm25)}
      </p>
      <p>
        + {fmt(b.weights.prior)} x metadata {fmt(b.prior)}
        {parts.length > 0 && ` (${parts.map(([k, v]) => `${k} ${fmt(v)}`).join(", ")})`}
      </p>
      {b.inputs?.llm_fit_score != null && <p className="opacity-80">Dataset Scout&apos;s own estimate: {b.inputs.llm_fit_score}</p>}
    </div>
  );
}
