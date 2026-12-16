"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { homeFor, useAuth } from "@/lib/auth";
import { demoCredentials, useDemoMode } from "@/lib/demo";

/**
 * One-click sign-in to the seeded student demo account. Rendered only while the API reports demo mode
 * (SEED_DEMO on, not production); the credentials are never shown on the page.
 */
export function TryDemo({ className, children = "Try the demo" }: { className?: string; children?: React.ReactNode }) {
  const demo = useDemoMode();
  const { login } = useAuth();
  const router = useRouter();
  const [pending, setPending] = React.useState(false);
  if (!demo) return null;
  return (
    <button
      type="button"
      className={className}
      disabled={pending}
      aria-busy={pending}
      onClick={async () => {
        setPending(true);
        try {
          const { email, password } = demoCredentials("student");
          const user = await login(email, password);
          router.push(homeFor(user.role));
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
