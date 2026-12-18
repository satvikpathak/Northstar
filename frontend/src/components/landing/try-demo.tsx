"use client";

/** Try the demo button: one click into the public read-only demo (no sign-up, no password, no key). */

import * as React from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { homeFor, useAuth } from "@/lib/auth";
import { useDemoMode } from "@/lib/demo";

/**
 * Opens a read-only demo session as the demo student (or faculty) through POST /api/demo/session. Rendered only
 * while the API reports the public demo (PUBLIC_DEMO on). No credentials are in the page or the bundle.
 */
export function TryDemo({
  className,
  children = "Try the demo, no sign-up",
  role = "student",
  to,
  ...rest
}: {
  className?: string;
  children?: React.ReactNode;
  role?: "student" | "faculty";
  /** Page to open after signing in; "{project}" stands for the demo team's first project. Default: the role's home. */
  to?: string;
  ref?: React.Ref<HTMLButtonElement>;
} & Omit<React.ButtonHTMLAttributes<HTMLButtonElement>, "onClick" | "type" | "className" | "children" | "role">) {
  const demo = useDemoMode();
  const { startDemo } = useAuth();
  const router = useRouter();
  const [pending, setPending] = React.useState(false);
  const [failed, setFailed] = React.useState(false);
  if (!demo) return null;
  return (
    <button
      {...rest}
      type="button"
      className={className}
      disabled={pending}
      aria-busy={pending}
      title={failed ? "The demo did not open. Please try again in a moment." : undefined}
      onClick={async () => {
        setPending(true);
        setFailed(false);
        try {
          const user = await startDemo(role);
          let next = to ?? homeFor(user.role);
          if (next.includes("{project}")) {
            // Signed in already: if the project list fails, land on the home page.
            const first = await api.projects.list().then((l) => l[0], () => undefined);
            next = first ? next.replace("{project}", String(first.id)) : homeFor(user.role);
          }
          router.push(next);
        } catch {
          setPending(false);
          setFailed(true);
        }
      }}
    >
      {pending ? "Opening the demo…" : failed ? "Try again" : children}
    </button>
  );
}
