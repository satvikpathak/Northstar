import { describe, expect, it } from "vitest";
import { keyFormActions, keyUsable } from "../ai-key";

const key = { provider: "openai" as const, model: "gpt-6-luna", last4: "WXYZ", created_at: null, updated_at: null };

describe("keyUsable", () => {
  it("is true only for a saved key the server can decrypt", () => {
    expect(keyUsable({ storage_configured: true, key: { ...key, usable: true } })).toBe(true);
    expect(keyUsable({ storage_configured: true, key: { ...key, usable: false } })).toBe(false);
    expect(keyUsable({ storage_configured: false, key: null })).toBe(false);
    expect(keyUsable(undefined)).toBe(false);
  });
});

describe("keyFormActions", () => {
  const saved = (usable: boolean) => ({ storage_configured: true, key: { ...key, usable } });
  it("offers Cancel only while replacing a usable key", () => {
    expect(keyFormActions(saved(true), true)).toEqual({ cancel: true, remove: false });
    expect(keyFormActions({ storage_configured: true, key: null }, false)).toEqual({ cancel: false, remove: false });
  });
  it("offers Delete, not a dead Cancel, for a key the server cannot read", () => {
    expect(keyFormActions(saved(false), false)).toEqual({ cancel: false, remove: true });
    expect(keyFormActions(saved(false), true)).toEqual({ cancel: false, remove: true });
  });
});
