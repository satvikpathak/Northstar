/** 404 for any unknown URL: the landing's outlined section numbers and the logo, in the current theme (Next still answers 404). */

import Link from "next/link";
import { Logo } from "@/components/logo";
import { ThemeToggle } from "@/components/theme-toggle";

export const metadata = { title: "Page not found" };

export default function NotFound() {
  return (
    <div className="flex min-h-dvh flex-col bg-grid">
      <header className="flex items-start justify-between px-4 pt-5 sm:px-6">
        <Logo className="text-[18px]" />
        <ThemeToggle />
      </header>
      <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col justify-center px-6 pb-24">
        <p
          aria-hidden
          className="motion-enter font-wordmark text-[clamp(6rem,24vw,13rem)] text-transparent select-none [-webkit-text-stroke:1.5px_var(--foreground)]"
        >
          404
        </p>
        <h1 className="motion-enter mt-6 font-display-tight text-[clamp(2rem,5vw,3.25rem)]" style={{ "--i": 1 } as React.CSSProperties}>
          This page could not be found.
        </h1>
        <p className="motion-enter mt-4 max-w-md text-sm text-muted-foreground" style={{ "--i": 2 } as React.CSSProperties}>
          The link may be old, or the page may have moved.
        </p>
        <div className="motion-enter mt-8 flex flex-wrap items-center gap-3" style={{ "--i": 3 } as React.CSSProperties}>
          <Link
            prefetch={false}
            href="/"
            className="inline-flex h-10 items-center rounded-full bg-foreground px-5 text-sm font-medium text-background outline-none transition-opacity hover:opacity-85 focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background"
          >
            Back to the start
          </Link>
          <Link
            prefetch={false}
            href="/dashboard"
            className="inline-flex h-10 items-center rounded-full border border-foreground/25 px-5 text-sm font-medium outline-none transition-colors hover:border-foreground focus-visible:ring-2 focus-visible:ring-ring"
          >
            Open my projects
          </Link>
        </div>
      </main>
    </div>
  );
}
