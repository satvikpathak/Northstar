import { afterEach, describe, expect, it, vi } from "vitest";
import { emitUnauthorized, getToken, onUnauthorized, setToken, storageChangesSession } from "../token";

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

  it("a 401 for an older token neither clears the current one nor signs out", () => {
    vi.stubGlobal("window", { localStorage: storage(false) });
    const listener = vi.fn();
    onUnauthorized(listener);
    setToken("demo");
    emitUnauthorized("old");
    expect(getToken()).toBe("demo");
    expect(listener).not.toHaveBeenCalled();
    emitUnauthorized("demo");
    expect(getToken()).toBeNull();
    expect(listener).toHaveBeenCalledOnce();
    onUnauthorized(null);
  });

  it("removes the stored token when saving a new one fails, so a reload cannot bring the old account back", () => {
    const local = storage(false);
    local.data.set("pp_token", "old");
    local.setItem = () => {
      throw new Error("QuotaExceededError");
    };
    vi.stubGlobal("window", { localStorage: local });
    setToken("new");
    expect(local.data.has("pp_token")).toBe(false);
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

describe("storageChangesSession", () => {
  afterEach(() => vi.unstubAllGlobals());
  // A working localStorage, and storage in step with it (a failed write elsewhere would leave memory in charge).
  const local = storage(false) as unknown as Storage;
  const session = {} as Storage;
  const ev = (key: string | null, newValue: string | null, storageArea: Storage | null = local) => ({ key, newValue, storageArea });

  it("reacts to another account's token, a sign-out and a clear of localStorage", () => {
    vi.stubGlobal("window", { localStorage: local });
    setToken(null);
    expect(storageChangesSession(ev("pp_token", "other"), "mine")).toBe(true);
    expect(storageChangesSession(ev("pp_token", null), "mine")).toBe(true);
    expect(storageChangesSession(ev(null, null), "mine")).toBe(true);
    expect(storageChangesSession(ev("pp_token", "new"), null)).toBe(true);
  });

  it("ignores the same token written again, other keys and sessionStorage", () => {
    vi.stubGlobal("window", { localStorage: local });
    setToken(null);
    expect(storageChangesSession(ev("pp_token", "mine"), "mine")).toBe(false);
    expect(storageChangesSession(ev("theme", "dark"), "mine")).toBe(false);
    expect(storageChangesSession(ev("pp_token", "other", session), "mine")).toBe(false);
    expect(storageChangesSession(ev(null, null), null)).toBe(false);
  });

  it("ignores everything when storage is blocked (the token lives in memory)", () => {
    vi.stubGlobal("window", {
      get localStorage(): Storage {
        throw new Error("SecurityError");
      },
    });
    expect(storageChangesSession(ev("pp_token", "other"), "mine")).toBe(false);
  });
});

describe("storageChangesSession while memory holds the session", () => {
  afterEach(() => {
    setToken(null);
    vi.unstubAllGlobals();
  });

  it("ignores other tabs when this tab's last write to storage failed", () => {
    const data = new Map<string, string>();
    const local = {
      getItem: (k: string) => data.get(k) ?? null,
      setItem: () => {
        throw new Error("QuotaExceededError");
      },
      removeItem: (k: string) => void data.delete(k),
    } as unknown as Storage;
    vi.stubGlobal("window", { localStorage: local });
    setToken("mine");
    expect(getToken()).toBe("mine");
    expect(storageChangesSession({ key: "pp_token", newValue: "other", storageArea: local }, "mine")).toBe(false);
  });
});
