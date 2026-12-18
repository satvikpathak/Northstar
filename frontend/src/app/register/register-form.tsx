"use client";

/** Register form: creates an account with useAuth().register, then opens the role's home page. */

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AuthShell } from "@/components/auth-shell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/ui/label";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { homeFor, useAuth } from "@/lib/auth";
import type { Role } from "@/lib/types";

export function RegisterForm() {
  const { register, status, user } = useAuth();
  const router = useRouter();
  const [form, setForm] = React.useState({ name: "", email: "", password: "", invite: "" });
  const [role, setRole] = React.useState<Extract<Role, "student" | "faculty">>("student");
  const [error, setError] = React.useState<string | null>(null);
  const [pending, setPending] = React.useState(false);

  React.useEffect(() => {
    if (status === "authenticated" && user) router.replace(homeFor(user.role));
  }, [status, user, router]);

  const tooShort = form.password.length > 0 && form.password.length < 8;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (form.password.length < 8) return setError("Password must be at least 8 characters.");
    setError(null);
    setPending(true);
    try {
      await register({
        name: form.name.trim(),
        email: form.email.trim(),
        password: form.password,
        role,
        ...(role === "faculty" && form.invite ? { invite_code: form.invite.trim() } : {}),
      });
      // The optional bring-your-own-key step; it can be skipped.
      router.replace("/welcome");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Registration failed");
      setPending(false);
    }
  }

  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm((f) => ({ ...f, [k]: e.target.value }));

  return (
    <AuthShell
      title="Create your account"
      subtitle="Start mentoring your project with five AI agents"
      footer={
        <>
          Already have an account?{" "}
          <Link prefetch={false} href="/login" className="font-medium text-foreground underline-offset-4 hover:underline">
            Log in
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="grid gap-4" noValidate>
        <Tabs value={role} onValueChange={(v) => setRole(v as typeof role)}>
          <TabsList className="grid w-full grid-cols-2" aria-label="Account type">
            <TabsTrigger value="student">Student</TabsTrigger>
            <TabsTrigger value="faculty">Faculty</TabsTrigger>
          </TabsList>
        </Tabs>
        <Field label="Full name" htmlFor="name">
          <Input id="name" autoComplete="name" required value={form.name} onChange={set("name")} />
        </Field>
        <Field label="University email" htmlFor="email">
          <Input id="email" type="email" autoComplete="email" required value={form.email} onChange={set("email")} placeholder="you@university.edu" />
        </Field>
        <Field label="Password" htmlFor="password" hint="At least 8 characters" error={tooShort ? "At least 8 characters" : undefined}>
          <Input id="password" type="password" autoComplete="new-password" required value={form.password} onChange={set("password")} aria-invalid={tooShort} />
        </Field>
        {role === "faculty" && (
          <Field label="Faculty invite code" htmlFor="invite" hint="Ask your department admin for the code.">
            <Input id="invite" required value={form.invite} onChange={set("invite")} />
          </Field>
        )}
        {error && (
          <p role="alert" className="rounded-md bg-destructive/10 px-3 py-2 text-[13px] text-destructive">
            {error}
          </p>
        )}
        <Button type="submit" loading={pending} disabled={!form.name || !form.email || !form.password}>
          Create account
        </Button>
      </form>
    </AuthShell>
  );
}
