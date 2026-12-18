"use client";

/** Login form: signs in with useAuth().login, then opens ?next= or the role's home; lists the demo accounts when the API runs in demo mode. */

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { GraduationCap, ShieldCheck, UserRound } from "lucide-react";
import { AuthShell } from "@/components/auth-shell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/ui/label";
import { WELCOME_SKIPPED, keyUsable } from "@/lib/ai-key";
import { api } from "@/lib/api";
import { homeFor, safeNext, useAuth } from "@/lib/auth";
import { DEMO_ACCOUNTS, DEMO_PASSWORD, MOCK } from "@/lib/config";
import { useDemoMode } from "@/lib/demo";

/** The optional key step once after sign-in, until the user saves a key or skips it (see /welcome). */
async function afterLogin(role: Parameters<typeof homeFor>[0]): Promise<string> {
  if (MOCK || localStorage.getItem(WELCOME_SKIPPED) === "1") return homeFor(role);
  try {
    const status = await api.account.aiKey();
    return keyUsable(status) || !status.storage_configured ? homeFor(role) : "/welcome";
  } catch {
    return homeFor(role);
  }
}

const DEMO_ICONS = { student: UserRound, faculty: GraduationCap, admin: ShieldCheck } as const;

export function LoginForm() {
  const { login, status, user } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const next = safeNext(params.get("next"));
  const demo = useDemoMode();
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const [pending, setPending] = React.useState(false);

  React.useEffect(() => {
    if (status === "authenticated" && user) router.replace(next ?? homeFor(user.role));
  }, [status, user, next, router]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setPending(true);
    try {
      const u = await login(email.trim(), password);
      router.replace(next ?? (await afterLogin(u.role)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
      setPending(false);
    }
  }

  return (
    <AuthShell
      title="Welcome back"
      subtitle="Log in to your project workspace"
      footer={
        <>
          New here?{" "}
          <Link prefetch={false} href="/register" className="font-medium text-foreground underline-offset-4 hover:underline">
            Create an account
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="grid gap-4" noValidate>
        <Field label="Email" htmlFor="email">
          <Input
            id="email"
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@university.edu"
            aria-invalid={!!error}
          />
        </Field>
        <Field label="Password" htmlFor="password">
          <Input
            id="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            aria-invalid={!!error}
          />
        </Field>
        {error && (
          <p role="alert" className="rounded-md bg-destructive/10 px-3 py-2 text-[13px] text-destructive">
            {error}
          </p>
        )}
        <Button type="submit" loading={pending} disabled={!email || !password}>
          Log in
        </Button>
      </form>
      {demo && (
      <div className="mt-6 border-t pt-5">
        <p className="mb-2.5 text-xs font-medium text-muted-foreground">
          Demo accounts
          {MOCK && <span className="ml-1 rounded bg-amber-500/15 px-1 text-amber-600 dark:text-amber-400">mock mode</span>}
        </p>
        <div className="grid grid-cols-3 gap-2">
          {DEMO_ACCOUNTS.map((a) => {
            const Icon = DEMO_ICONS[a.role];
            return (
              <button
                key={a.email}
                type="button"
                onClick={() => {
                  setEmail(a.email);
                  setPassword(DEMO_PASSWORD);
                  setError(null);
                }}
                className="flex flex-col items-center gap-1 rounded-lg border bg-background px-2 py-2.5 text-xs capitalize transition-colors outline-none hover:border-primary/40 hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"
              >
                <Icon className="size-4 text-muted-foreground" />
                {a.role}
              </button>
            );
          })}
        </div>
      </div>
      )}
    </AuthShell>
  );
}
