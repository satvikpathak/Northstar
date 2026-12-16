"use client";

/** Top progress bar for client navigations; its state lives in lib/route-progress.ts. */

import * as React from "react";
import { usePathname, useSearchParams } from "next/navigation";
import { doneRouteProgress, isInternalNavigation, startRouteProgress, subscribeRouteProgress } from "@/lib/route-progress";

const CAP_MS = 8_000;

/**
 * The top progress bar (src/lib/route-progress.ts explains why). It animates transform and opacity only, so it
 * never triggers layout. Rendered once in the root layout.
 */
export function RouteProgress() {
  const bar = React.useRef<HTMLDivElement>(null);
  const pathname = usePathname();
  const search = useSearchParams();
  const url = `${pathname}?${search?.toString() ?? ""}`;

  React.useEffect(() => {
    let cap: ReturnType<typeof setTimeout> | undefined;
    let hide: ReturnType<typeof setTimeout> | undefined;
    const el = bar.current;
    if (!el) return;
    const off = subscribeRouteProgress((state) => {
      clearTimeout(cap);
      clearTimeout(hide);
      if (state === "start") {
        el.dataset.state = "start";
        cap = setTimeout(doneRouteProgress, CAP_MS);
      } else if (el.dataset.state === "start") {
        el.dataset.state = "done";
        hide = setTimeout(() => (el.dataset.state = "idle"), 300);
      }
    });
    // Capture phase: runs before any handler can stop the event, in the same frame as the press.
    const onPointerDown = (e: PointerEvent) => {
      const a = (e.target as Element | null)?.closest?.("a[href]") as HTMLAnchorElement | null;
      if (!a) return;
      const go = isInternalNavigation({
        button: e.button,
        modified: e.metaKey || e.ctrlKey || e.shiftKey || e.altKey,
        href: a.getAttribute("href"),
        target: a.getAttribute("target"),
        download: a.hasAttribute("download"),
        current: window.location.href,
      });
      if (go) startRouteProgress();
    };
    const finish = () => doneRouteProgress();
    document.addEventListener("pointerdown", onPointerDown, true);
    window.addEventListener("popstate", finish);
    window.addEventListener("pageshow", finish);
    return () => {
      off();
      clearTimeout(cap);
      clearTimeout(hide);
      document.removeEventListener("pointerdown", onPointerDown, true);
      window.removeEventListener("popstate", finish);
      window.removeEventListener("pageshow", finish);
    };
  }, []);

  // The URL changed: the new page is in.
  React.useLayoutEffect(() => {
    doneRouteProgress();
  }, [url]);

  return <div ref={bar} className="route-progress" data-state="idle" aria-hidden="true" />;
}
