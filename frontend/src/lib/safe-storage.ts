/**
 * localStorage / sessionStorage that never throws. Browsers can refuse storage outright (Incognito blocks it for a
 * framed page on another site, Safari private mode, strict privacy settings): then reads give null and writes
 * report false, and the caller carries on without it.
 */

export type StorageKind = "local" | "session";

function area(kind: StorageKind): Storage | null {
  if (typeof window === "undefined") return null;
  try {
    return kind === "local" ? window.localStorage : window.sessionStorage;
  } catch {
    return null; // even reading the property can throw
  }
}

export const safeStorage = {
  /** The stored value, null when there is none, undefined when storage cannot be read at all. */
  read(kind: StorageKind, key: string): string | null | undefined {
    const s = area(kind);
    if (!s) return undefined;
    try {
      return s.getItem(key);
    } catch {
      return undefined;
    }
  },
  get(kind: StorageKind, key: string): string | null {
    return safeStorage.read(kind, key) ?? null;
  },
  /** True when the value was stored. */
  set(kind: StorageKind, key: string, value: string): boolean {
    const s = area(kind);
    if (!s) return false;
    try {
      s.setItem(key, value);
      return true;
    } catch {
      return false;
    }
  },
  /** True when the key is gone from storage. */
  remove(kind: StorageKind, key: string): boolean {
    const s = area(kind);
    if (!s) return false;
    try {
      s.removeItem(key);
      return true;
    } catch {
      return false;
    }
  },
};
