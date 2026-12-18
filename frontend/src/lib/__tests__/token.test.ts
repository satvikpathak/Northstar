import { afterEach, describe, expect, it, vi } from "vitest";
import { getToken, setToken } from "../token";

function storage(blocked: boolean) {
  const data = new Map<string, string>();
  const guard = () => {
    if (blocked) throw new Error("SecurityError: storage is blocked in this frame");
  };
  return {
    getItem: (k: string) => (guard(), data.get(k) ?? null),
    setItem: (k: string, v: string) => (guard(), void data.set(k, v)),
    removeItem: (k: string) => (guard(), void data.delete(k)),
    data,
  };
}

describe("token", () => {
  afterEach(() => {
    setToken(null);
    vi.unstubAllGlobals();
  });

  it("keeps the token in localStorage", () => {
    const local = storage(false);
    vi.stubGlobal("window", { localStorage: local });
    setToken("abc");
    expect(local.data.get("pp_token")).toBe("abc");
    expect(getToken()).toBe("abc");
  });

  it("signs out with the other tabs: a token removed from storage is gone here too", () => {
    const local = storage(false);
    vi.stubGlobal("window", { localStorage: local });
    setToken("abc");
    local.data.delete("pp_token"); // another tab logged out
    expect(getToken()).toBeNull();
  });

  it("never returns a stale stored token when saving the new one failed", () => {
    const local = storage(false);
    local.data.set("pp_token", "old");
    local.setItem = () => {
      throw new Error("QuotaExceededError");
    };
    vi.stubGlobal("window", { localStorage: local });
    setToken("new");
    expect(getToken()).toBe("new");
  });

  it("keeps the session in memory when storage is blocked (a framed page with third-party storage off)", () => {
    vi.stubGlobal("window", { localStorage: storage(true) });
    setToken("framed");
    expect(getToken()).toBe("framed");
    setToken(null);
    expect(getToken()).toBeNull();
  });
});
