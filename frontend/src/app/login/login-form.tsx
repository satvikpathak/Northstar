"use client";

/** Login form: signs in with useAuth().login, then opens ?next= or the role's home; offers the one-click read-only demo when the API has it on. */

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { GraduationCap, UserRound } from "lucide-react";
import { AuthShell } from "@/components/auth-shell";
import { TryDemo } from "@/components/landing/try-demo";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/ui/label";
import { WELCOME_SKIPPED, keyUsable } from "@/lib/ai-key";
import { api } from "@/lib/api";
import { homeFor, safeNext, useAuth } from "@/lib/auth";
import { MOCK } from "@/lib/config";
import { useDemoMode } from "@/lib/demo";
import { safeStorage } from "@/lib/safe-storage";

/** The optional key step once after sign-in, until the user saves a key or skips it (see /welcome). */
async function afterLogin(role: Parameters<typeof homeFor>[0]): Promise<string> {
  if (MOCK || safeStorage.get("local", WELCOME_SKIPPED) === "1") return homeFor(role);
  try {
    const status = await api.account.aiKey();
    return keyUsable(status) || !status.storage_configured ? homeFor(role) : "/welcome";
  } catch {
    return homeFor(role);
  }
}

const DEMO_VIEWS = [
  { role: "student", label: "Student view", Icon: UserRound },
  { role: "faculty", label: "Faculty view", Icon: GraduationCap },
] as const;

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
          <p className="text-sm font-medium">
            Just looking? Try the demo, no sign-up
            {MOCK && <span className="ml-1 rounded bg-amber-500/15 px-1 text-xs text-amber-600 dark:text-amber-400">mock mode</span>}
          </p>
          <p className="mt-1 text-xs text-muted-foreground">A real project, read-only. Agent buttons replay real recorded runs.</p>
          <div className="mt-3 grid grid-cols-2 gap-2">
            {DEMO_VIEWS.map(({ role, label, Icon }) => (
              <TryDemo
                key={role}
                role={role}
                className="flex flex-col items-center gap-1 rounded-lg border bg-background px-2 py-2.5 text-xs transition-colors outline-none hover:border-primary/40 hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
              >
                <Icon className="size-4 text-muted-foreground" aria-hidden />
                {label}
              </TryDemo>
            ))}
          </div>
        </div>
      )}
    </AuthShell>
  );
}
