/**
 * "The server is waking up" state, shared by the API client and the banner (src/components/waking-banner.tsx).
 *
 * The API runs on a free host that sleeps after 15 minutes without traffic and needs up to about a minute to
 * start again. Meanwhile a request either hangs or the edge answers 503 {code: "waking_up"} (src/lib/api.ts
 * retries those GETs). The banner shows while any request has been pending longer than SLOW_MS or is waiting to
 * retry, so a slow first click explains itself instead of looking broken.
 */

export const SLOW_MS = 3_000;

type Listener = () => void;

let slow = 0;
let retrying = 0;
let waking = false;
const listeners = new Set<Listener>();

function update(): void {
  const next = slow > 0 || retrying > 0;
  if (next === waking) return;
  waking = next;
  for (const listener of listeners) listener();
}

export function isWaking(): boolean {
  return waking;
}

/** For useSyncExternalStore. Returns the unsubscribe function. */
export function subscribeWaking(listener: Listener): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Call when a request starts; call the returned function (once or more) when it ends. */
export function trackRequest(): () => void {
  let isSlow = false;
  let ended = false;
  const timer = setTimeout(() => {
    isSlow = true;
    slow += 1;
    update();
  }, SLOW_MS);
  return () => {
    if (ended) return;
    ended = true;
    clearTimeout(timer);
    if (isSlow) {
      slow -= 1;
      update();
    }
  };
}

/** Call while a request waits to retry a waking_up answer; call the returned function when the wait ends. */
export function markRetrying(): () => void {
  let ended = false;
  retrying += 1;
  update();
  return () => {
    if (ended) return;
    ended = true;
    retrying -= 1;
    update();
  };
}

/** Tests only: back to the initial state. */
export function resetWaking(): void {
  slow = 0;
  retrying = 0;
  waking = false;
  listeners.clear();
}
