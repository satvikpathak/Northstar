import { describe, expect, it } from "vitest";
import { demoMaySend } from "../read-only";

describe("demoMaySend", () => {
  it("lets a demo session read everything", () => {
    expect(demoMaySend("GET", "/projects/3")).toBe(true);
    expect(demoMaySend("get", "/account/export")).toBe(true);
  });
  it("lets the agent actions and trained models through (they replay or run locally)", () => {
    expect(demoMaySend("POST", "/projects/3/chat")).toBe(true);
    expect(demoMaySend("POST", "/projects/3/agents/scope/run")).toBe(true);
    expect(demoMaySend("POST", "/projects/3/submissions/9/review")).toBe(true);
    expect(demoMaySend("POST", "/ml/research-area")).toBe(true);
    expect(demoMaySend("POST", "/demo/session")).toBe(true);
  });
  it("stops every other write", () => {
    for (const [method, path] of [
      ["POST", "/projects"],
      ["PATCH", "/projects/3"],
      ["DELETE", "/projects/3"],
      ["POST", "/projects/3/duplicate"],
      ["POST", "/projects/3/checkin"],
      ["POST", "/projects/3/submissions"],
      ["PUT", "/account/ai-key"],
      ["DELETE", "/account"],
      ["PATCH", "/projects/3/chat"],
      ["POST", "/projects/3/chat/../duplicate"],
    ]) {
      expect(demoMaySend(method, path), `${method} ${path}`).toBe(false);
    }
  });
});
