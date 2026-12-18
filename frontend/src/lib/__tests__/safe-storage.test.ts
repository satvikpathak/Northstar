import { afterEach, describe, expect, it, vi } from "vitest";
import { safeStorage } from "../safe-storage";

const throwing = {
  getItem: () => {
    throw new Error("SecurityError");
  },
  setItem: () => {
    throw new Error("SecurityError");
  },
  removeItem: () => {
    throw new Error("SecurityError");
  },
};

describe("safeStorage", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("never throws when storage is blocked (a framed page in Incognito)", () => {
    vi.stubGlobal("window", {
      localStorage: throwing,
      sessionStorage: throwing,
    });
    for (const kind of ["local", "session"] as const) {
      expect(safeStorage.get(kind, "k")).toBeNull();
      expect(safeStorage.read(kind, "k")).toBeUndefined();
      expect(safeStorage.set(kind, "k", "v")).toBe(false);
      expect(safeStorage.remove(kind, "k")).toBe(false);
    }
  });

  it("never throws when reading the storage object itself fails", () => {
    const w = {};
    Object.defineProperty(w, "localStorage", {
      get: () => {
        throw new Error("SecurityError");
      },
    });
    Object.defineProperty(w, "sessionStorage", {
      get: () => {
        throw new Error("SecurityError");
      },
    });
    vi.stubGlobal("window", w);
    expect(safeStorage.get("local", "k")).toBeNull();
    expect(safeStorage.set("session", "k", "v")).toBe(false);
  });

  it("reads and writes when storage works", () => {
    const data = new Map<string, string>();
    const ok = {
      getItem: (k: string) => data.get(k) ?? null,
      setItem: (k: string, v: string) => void data.set(k, v),
      removeItem: (k: string) => void data.delete(k),
    };
    vi.stubGlobal("window", { localStorage: ok, sessionStorage: ok });
    expect(safeStorage.set("local", "k", "v")).toBe(true);
    expect(safeStorage.get("local", "k")).toBe("v");
    expect(safeStorage.remove("local", "k")).toBe(true);
    expect(safeStorage.read("local", "k")).toBeNull();
  });
});
