"use client";

/** Banner shown while the sleeping API starts up; its state comes from lib/waking.ts. */

import * as React from "react";
import { LoaderCircle } from "lucide-react";
import { isWaking, subscribeWaking } from "@/lib/waking";

/**
 * Shown while the API is slow to answer, which on the free host almost always means it was asleep and is starting
 * (src/lib/waking.ts). Rendered once in the root layout; polite, so screen readers announce it without interrupting.
 */
export function WakingBanner() {
  const waking = React.useSyncExternalStore(subscribeWaking, isWaking, () => false);
  return (
    <div
      role="status"
      aria-live="polite"
      className="pointer-events-none fixed inset-x-0 bottom-4 z-50 flex justify-center px-4"
    >
      {waking && (
        <div className="pointer-events-auto flex max-w-md items-start gap-3 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950 shadow-lg dark:border-amber-700 dark:bg-amber-950 dark:text-amber-50">
          <LoaderCircle className="mt-0.5 size-4 shrink-0 motion-safe:animate-spin" aria-hidden="true" />
          <p>
            <span className="font-medium">Waking up the server.</span> It sleeps when nobody has used it for a
            while; the first request can take up to a minute. Your page will load on its own.
          </p>
        </div>
      )}
    </div>
  );
}
