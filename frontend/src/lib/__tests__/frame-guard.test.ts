import { describe, expect, it } from "vitest";
import { blockedInFrame } from "@/components/frame-guard";

describe("frame guard", () => {
  it("hides settings, admin and the key step inside another site's frame only", () => {
    expect(blockedInFrame("/settings", true)).toBe(true);
    expect(blockedInFrame("/admin/agents", true)).toBe(true);
    expect(blockedInFrame("/welcome", true)).toBe(true);
    expect(blockedInFrame("/settings", false)).toBe(false);
    expect(blockedInFrame("/dashboard", true)).toBe(false);
  });
});
