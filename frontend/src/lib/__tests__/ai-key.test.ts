import { describe, expect, it } from "vitest";
import { keyUsable } from "../ai-key";

const key = { provider: "openai" as const, model: "gpt-6-luna", last4: "WXYZ", created_at: null, updated_at: null };

describe("keyUsable", () => {
  it("is true only for a saved key the server can decrypt", () => {
    expect(keyUsable({ storage_configured: true, key: { ...key, usable: true } })).toBe(true);
    expect(keyUsable({ storage_configured: true, key: { ...key, usable: false } })).toBe(false);
    expect(keyUsable({ storage_configured: false, key: null })).toBe(false);
    expect(keyUsable(undefined)).toBe(false);
  });
});
