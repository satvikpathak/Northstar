"use client";

/** Safety net for any page: a calm message and a retry instead of the browser's bare "Application error". */

import * as React from "react";
import { useRouter } from "next/navigation";

export default function PageError({
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  const router = useRouter();
  return (
    <main className="mx-auto flex min-h-[60vh] max-w-md flex-col items-center justify-center gap-3 px-6 text-center">
      <h1 className="text-lg font-medium">Something went wrong on this page</h1>
      <p className="text-sm text-muted-foreground">
        It was not your fault. Try again, or go back to the start.
      </p>
      <div className="mt-2 flex gap-2">
        <button
          type="button"
          onClick={() =>
            React.startTransition(() => {
              router.refresh(); // fetch the page's server data again, then render it
              reset();
            })
          }
          className="rounded-full bg-foreground px-4 py-2 text-sm font-medium text-background"
        >
          Try again
        </button>
        {/* eslint-disable-next-line @next/next/no-html-link-for-pages -- a full page load, to start over from a clean state */}
        <a
          href="/"
          className="rounded-full border px-4 py-2 text-sm font-medium"
        >
          Home
        </a>
      </div>
    </main>
  );
}
