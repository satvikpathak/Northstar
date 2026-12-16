"use client";

/** Banner on every page while the API runs the scripted test model instead of Claude. */

import { useSimulatedModel } from "@/lib/demo";

/** One quiet line, on every page, while the API runs the scripted test model. Production refuses that model, so
 *  this never shows on the live site. */
export function SimulatedBanner() {
  const on = useSimulatedModel();
  if (!on) return null;
  return (
    <div
      role="status"
      className="pointer-events-none fixed top-1.5 left-1/2 z-[60] max-w-[calc(100vw-1rem)] -translate-x-1/2 rounded-full border border-amber-500/40 bg-background/90 px-3 py-1 text-center text-[11px] leading-tight text-amber-700 backdrop-blur dark:text-amber-400"
    >
      Simulated model: agent answers are scripted for testing
    </div>
  );
}
