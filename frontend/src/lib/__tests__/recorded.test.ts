import { describe, expect, it } from "vitest";
import { priceText } from "../ai-key";
import { toAgentEvent } from "../sse";
import { TraceBuilder } from "../trace";

const banner = {
  label: "Recorded run",
  agent: "mentor",
  question: "What should we do first?",
  project_title: "Pneumonia detection from chest X-rays",
  model: "claude-opus-5-5",
  recorded_at: "2026-12-16 12:23:09",
  original_cost_usd: 0.06,
  note: "No API key is saved for your account.",
};

describe("recorded runs (demo mode)", () => {
  it("parses the recorded banner event instead of dropping it", () => {
    const ev = toAgentEvent({ event: "recorded", data: JSON.stringify(banner) });
    expect(ev?.type).toBe("recorded");
    expect(ev && ev.type === "recorded" ? ev.data.label : null).toBe("Recorded run");
  });

  it("keeps the banner out of the trace tree and replays the run with negative ids", () => {
    const builder = new TraceBuilder("mentor");
    builder.apply({ type: "recorded", data: banner });
    builder.apply({ type: "run_started", data: { run_id: -1007, agent: "mentor", model: "claude-opus-5-5", parent_run_id: null } });
    builder.apply({ type: "text", data: { run_id: -1007, agent: "mentor", delta: "Start with the data." } });
    builder.apply({ type: "run_finished", data: { run_id: -1007, agent: "mentor", status: "done", final_text: "Start with the data." } });
    expect(builder.root.runId).toBe(-1007);
    expect(builder.root.status).toBe("done");
    expect(builder.root.items.map((i) => i.kind)).toEqual(["text"]);
  });
});

describe("priceText", () => {
  it("shows input and output prices per million tokens", () => {
    expect(priceText(1, 5)).toBe("$1.00 in / $5.00 out per 1M tokens");
    expect(priceText(0.1, 0.5)).toBe("$0.10 in / $0.50 out per 1M tokens");
  });
});
