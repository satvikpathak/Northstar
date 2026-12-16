/** Formats the formula the API reports for a checklist prior. */

import type { ChecklistPrior } from "@/lib/ml";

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
