/** Auth token persistence (localStorage) plus a hook for global 401 handling. */

import { safeStorage } from "./safe-storage";
export const TOKEN_KEY = "pp_token";

// The token also lives in memory, for pages where storage is blocked or full: private modes, or the app shown in a
// frame on another site with third-party storage turned off. The session then lasts until the page reloads.
let memoryToken: string | null = null;
// False after a write to storage failed: storage may still hold an older token, so memory is the truth.
let storageInSync = true;

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  if (!storageInSync) return memoryToken;
  // Storage works and is in step: it is the truth (a logout in another tab removes the token here too).
  const stored = safeStorage.read("local", TOKEN_KEY);
  return stored === undefined ? memoryToken : stored;
}

export function setToken(token: string | null): void {
  if (typeof window === "undefined") return;
  memoryToken = token;
  storageInSync = token ? safeStorage.set("local", TOKEN_KEY, token) : safeStorage.remove("local", TOKEN_KEY);
  // A new token that could not be stored: drop the older stored one, so a reload cannot bring that account back.
  if (token && !storageInSync) safeStorage.remove("local", TOKEN_KEY);
}

type Listener = () => void;
let unauthorizedListener: Listener | null = null;

export function onUnauthorized(listener: Listener | null): void {
  unauthorizedListener = listener;
}

/** A request answered 401. ``usedToken`` is the token it was sent with: when the session has changed since (for
 *  example "Try the demo" while a slow first request was waiting), the answer is about an old session and changes
 *  nothing. */
export function emitUnauthorized(usedToken?: string | null): void {
  if (usedToken !== undefined && usedToken !== getToken()) return;
  setToken(null);
  unauthorizedListener?.();
}
