/**
 * Click feedback for client navigations: a thin bar at the top starts in the same frame as the pointerdown on an
 * internal link (or right before a programmatic router.push), and finishes when the URL changes. Pages here render
 * per request, so the click-to-content time is a server round trip; this makes the click feel instant without a
 * streamed loading.tsx (which costs first loads and turns notFound() into a 200).
 * The DOM work lives in src/components/route-progress.tsx; this module is the tiny shared store plus the pure filter.
 */

type Listener = (state: "start" | "done") => void;
const listeners = new Set<Listener>();

export function subscribeRouteProgress(listener: Listener): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Call right before router.push()/replace() to a different URL. */
export function startRouteProgress(): void {
  for (const l of listeners) l("start");
}

export function doneRouteProgress(): void {
  for (const l of listeners) l("done");
}

export type LinkClick = {
  button: number;
  modified: boolean; // meta, ctrl, shift or alt held
  href: string | null;
  target: string | null;
  download: boolean;
  current: string; // location.href
};

/** True when a pointerdown on this anchor will become a client navigation to another page of this app. */
export function isInternalNavigation({ button, modified, href, target, download, current }: LinkClick): boolean {
  if (button !== 0 || modified || download || !href) return false;
  if (target && target !== "_self") return false;
  let to: URL;
  let from: URL;
  try {
    from = new URL(current);
    to = new URL(href, from);
  } catch {
    return false;
  }
  if (to.origin !== from.origin) return false;
  // Same page (or only the #hash differs): no navigation to wait for.
  return to.pathname !== from.pathname || to.search !== from.search;
}
