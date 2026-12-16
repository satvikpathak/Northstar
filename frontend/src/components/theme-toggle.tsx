"use client";

/** Light / dark theme switch button (next-themes). */

import * as React from "react";
import { useTheme } from "next-themes";
import { cn } from "@/lib/utils";

/**
 * Black / white theme switch. next-themes stores the choice in localStorage and sets the `dark` class on <html>
 * from an inline script before first paint, so there is no flash of the wrong theme.
 */
export function ThemeToggle({ className }: { className?: string }) {
  const { resolvedTheme, setTheme } = useTheme();
  const [mounted, setMounted] = React.useState(false);
  React.useEffect(() => setMounted(true), []);
  const dark = mounted && resolvedTheme === "dark";
  return (
    <button
      type="button"
      role="switch"
      aria-checked={dark}
      aria-label="Dark theme"
      title={dark ? "Switch to white" : "Switch to black"}
      onClick={() => setTheme(dark ? "light" : "dark")}
      className={cn(
        "touch-target group relative inline-flex h-5 w-9 shrink-0 items-center rounded-full border border-foreground/80 p-0.5 outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background",
        className,
      )}
    >
      <span
        aria-hidden
        className={cn(
          "block size-3.5 rounded-full bg-foreground transition-transform duration-300 ease-[cubic-bezier(.2,.8,.2,1)]",
          dark ? "translate-x-4" : "translate-x-0",
        )}
      />
    </button>
  );
}
