import { describe, expect, it } from "vitest";
import type { ChecklistPrior } from "@/lib/ml";
import { priorFormula } from "@/lib/prior";

const base: ChecklistPrior = { label: "unclear", signal: 0.2, similarity: 0.09, coverage: 0.2, best_marker: null };

describe("priorFormula: the tooltip states the formula the API used", () => {
  it("coverage only (the default ML_PRIOR_SIGNAL)", () => {
    const text = priorFormula({ ...base, variant: "coverage", weights: { similarity: 0, coverage: 1 }, met_at: 0.3, missing_below: 0.16 });
    expect(text).toBe(
      "signal 0.20 = keyword coverage (0.20) (ML_PRIOR_SIGNAL=coverage). Likely met at 0.30 or above, likely missing below 0.16.",
    );
    expect(text).not.toMatch(/similarity/);
  });

  it("similarity only", () => {
    expect(priorFormula({ ...base, signal: 0.09, variant: "similarity", weights: { similarity: 1, coverage: 0 } })).toBe(
      "signal 0.09 = best-passage similarity (0.09) (ML_PRIOR_SIGNAL=similarity).",
    );
  });

  it("combined uses the reported weights", () => {
    expect(priorFormula({ ...base, signal: 0.15, variant: "combined", weights: { similarity: 0.5, coverage: 0.5 } })).toBe(
      "signal 0.15 = 0.50 x best-passage similarity (0.09) + 0.50 x keyword coverage (0.20) (ML_PRIOR_SIGNAL=combined).",
    );
  });

  it("an older review without the recorded formula never shows an assumed one", () => {
    const text = priorFormula(base);
    expect(text).toContain("formula not recorded");
    expect(text).not.toMatch(/half/);
  });
});
