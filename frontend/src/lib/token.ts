/** Auth token persistence (localStorage) plus a hook for global 401 handling. */
const TOKEN_KEY = "pp_token";

// The token also lives in memory, for pages where storage is blocked: private modes, or the app shown in a frame on
// another site with third-party storage turned off. The session then lasts until the page reloads.
let memoryToken: string | null = null;

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    // Storage works: it is the truth (a logout in another tab removes the token here too).
    return window.localStorage.getItem(TOKEN_KEY);
  } catch {
    return memoryToken; // storage blocked: this page's own session
  }
}

export function setToken(token: string | null): void {
  if (typeof window === "undefined") return;
  memoryToken = token;
  try {
    if (token) window.localStorage.setItem(TOKEN_KEY, token);
    else window.localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* storage unavailable: the in-memory token keeps this page signed in */
  }
}

type Listener = () => void;
let unauthorizedListener: Listener | null = null;

export function onUnauthorized(listener: Listener | null): void {
  unauthorizedListener = listener;
}

export function emitUnauthorized(): void {
  setToken(null);
  unauthorizedListener?.();
}
