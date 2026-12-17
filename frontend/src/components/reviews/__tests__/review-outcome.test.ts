import { describe, expect, it } from "vitest";
import { reviewOutcome } from "@/components/reviews/review-bits";

// A review the reviewer never finalised (failed, or still running) has no score, verdict, strengths or next actions
// yet: the detail page must not show a 0 score, a "Reviewed" verdict or "Nothing to do. Nice work." for it.
describe("reviewOutcome", () => {
  it("gives a finished review its score and verdict", () => {
    const o = reviewOutcome({ status: "done", overall_score: 82, verdict: "Strong progress" });
    expect(o).toMatchObject({ score: 82, label: "Strong progress", variant: "success" });
    expect(o.noStrengths).toBe("No strengths recorded.");
    expect(o.noNextActions).toBe("Nothing to do. Nice work.");
  });

  it("falls back to 'Reviewed' when a finished review has no verdict text", () => {
    expect(reviewOutcome({ status: "done", overall_score: 40, verdict: "" })).toMatchObject({
      label: "Reviewed",
      variant: "danger",
    });
  });

  it("shows a failed review as failed, with no score and no praise", () => {
    const o = reviewOutcome({ status: "failed", overall_score: 0, verdict: "" });
    expect(o.score).toBeNull();
    expect(o).toMatchObject({ label: "Failed", variant: "danger" });
    expect(o.noNextActions).not.toMatch(/nice work/i);
    expect(o.noStrengths).not.toBe("No strengths recorded.");
  });

  it("shows a running review as running, with no score", () => {
    expect(reviewOutcome({ status: "running", overall_score: 0, verdict: "" })).toMatchObject({
      score: null,
      label: "Running",
      variant: "info",
    });
  });
});
