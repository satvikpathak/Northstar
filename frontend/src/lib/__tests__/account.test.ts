import { describe, expect, it } from "vitest";
import { typedConfirmMatches } from "../account";
import { mockRequest } from "../mock/handler";

describe("typedConfirmMatches", () => {
  it("accepts the exact text, ignoring spaces at either end", () => {
    expect(typedConfirmMatches("  delete my account ", "delete my account")).toBe(true);
    expect(typedConfirmMatches("Crop Disease Detection", "Crop Disease Detection")).toBe(true);
  });

  it("refuses a different, partial or differently cased text", () => {
    expect(typedConfirmMatches("delete my", "delete my account")).toBe(false);
    expect(typedConfirmMatches("crop disease detection", "Crop Disease Detection")).toBe(false);
  });

  it("never matches an empty expected text", () => {
    expect(typedConfirmMatches("", "   ")).toBe(false);
  });
});

describe("mock mode has the public landing routes", () => {
  it("answers /public/stats and /public/agents from the mock data", async () => {
    const stats = await mockRequest<{ tests: number | null; tools: number }>("GET", "/public/stats", {});
    expect(stats.tests).toBeNull();
    expect(stats.tools).toBeGreaterThan(0);
    const agents = await mockRequest<{ count: number; agents: { key: string }[] }>("GET", "/public/agents", {});
    expect(agents.count).toBe(agents.agents.length);
    expect(agents.agents.map((a) => a.key)).toContain("mentor");
  });
});
