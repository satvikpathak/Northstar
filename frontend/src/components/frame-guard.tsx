"use client";

/** Settings, admin and the key step never show inside another site's frame, even when reached by an in-app link
 *  (a client-side navigation keeps the framed document's CSP). They offer to open in a new tab instead. */

import * as React from "react";
import { usePathname } from "next/navigation";
import { isFrameablePath } from "@/lib/csp";

export function blockedInFrame(pathname: string, framed: boolean): boolean {
  return framed && !isFrameablePath(pathname);
}

function isFramed(): boolean {
  try {
    return window.top !== window.self;
  } catch {
    return true; // reading window.top failed: a cross-origin parent
  }
}

export function FrameGuard({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [framed, setFramed] = React.useState<boolean | null>(null); // null until checked after mount
  React.useEffect(() => setFramed(isFramed()), []);
  if (framed === null && !isFrameablePath(pathname)) return null; // never flash a guarded page before the check
  if (!blockedInFrame(pathname, framed ?? false)) return <>{children}</>;
  return (
    <div className="mx-auto max-w-xl px-6 py-16 text-sm">
      <p className="font-medium">This page opens in its own tab.</p>
      <p className="mt-2 text-muted-foreground">
        Settings, admin and AI key pages are not shown inside other sites.{" "}
        <a
          href={pathname}
          target="_blank"
          rel="noopener noreferrer"
          className="font-medium text-foreground underline underline-offset-2"
        >
          Open it in a new tab (you may need to sign in there)
        </a>
      </p>
    </div>
  );
}
