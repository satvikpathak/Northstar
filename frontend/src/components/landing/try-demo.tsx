"use client";

/** Try the demo button: one-click sign-in to the seeded demo account, used on the landing page. */

import * as React from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { homeFor, useAuth } from "@/lib/auth";
import { demoCredentials, useDemoMode } from "@/lib/demo";

/**
 * One-click sign-in to the seeded student demo account. Rendered only while the API reports demo mode
 * (SEED_DEMO on, not production); the credentials are never shown on the page.
 */
export function TryDemo({
  className,
  children = "Try the demo",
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
  const { login } = useAuth();
  const router = useRouter();
  const [pending, setPending] = React.useState(false);
  if (!demo) return null;
  return (
    <button
      {...rest}
      type="button"
      className={className}
      disabled={pending}
      aria-busy={pending}
      onClick={async () => {
        setPending(true);
        try {
          const { email, password } = demoCredentials(role);
          const user = await login(email, password);
          let next = to ?? homeFor(user.role);
          if (next.includes("{project}")) {
            // Signed in already: if the project list fails, land on the home page, not back on /login.
            const first = await api.projects.list().then((l) => l[0], () => undefined);
            next = first ? next.replace("{project}", String(first.id)) : homeFor(user.role);
          }
          router.push(next);
        } catch {
          setPending(false);
          router.push("/login");
        }
      }}
    >
      {pending ? "Signing in…" : children}
    </button>
  );
}
