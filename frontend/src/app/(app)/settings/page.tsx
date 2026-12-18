"use client";

/**
 * Settings: your account, "Download my data" (GET /api/account/export), deleting a project you own
 * (DELETE /api/projects/{id}, confirmed by typing its name) and "Delete my account" (DELETE /api/account, confirmed
 * by your password and a typed phrase; then you are signed out). Reached from the account menu.
 */

import * as React from "react";
import { useMutation } from "@tanstack/react-query";
import { Download, FolderX, UserX } from "lucide-react";
import { toast } from "sonner";
import { AiKeyForm } from "@/components/ai-key/ai-key-form";
import { DeleteProjectDialog } from "@/components/project/delete-project-dialog";
import { ErrorState, PageHeader } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { downloadMyData, typedConfirmMatches } from "@/lib/account";
import { cn } from "@/lib/utils";
import { api, isApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { DELETE_ACCOUNT_PHRASE, PASSWORD_MAX_CHARS } from "@/lib/limits";
import { useProjects } from "@/lib/queries";
import type { ProjectSummary } from "@/lib/types";

function errorText(err: unknown): string {
  return err instanceof Error ? err.message : "Something went wrong. Please try again.";
}

/* ---------- Download my data ---------- */

function ExportSection() {
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  async function download() {
    setBusy(true);
    setError(null);
    try {
      await downloadMyData();
      toast.success("Your data was downloaded", { description: "One JSON file with everything Northstar holds about you." });
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Download my data</CardTitle>
        <CardDescription>
          Your profile, the projects you own with everything in them, your work in other teams&apos; projects and the
          spend accounting of your agent runs, as one JSON file. Your password is never included.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid justify-items-start gap-2">
        <Button variant="outline" onClick={download} loading={busy}>
          <Download /> Download my data
        </Button>
        {error && (
          <p role="alert" className="text-xs text-destructive">
            Could not download your data: {error}
          </p>
        )}
      </CardContent>
    </Card>
  );
}

/* ---------- Delete a project you own ---------- */

function ProjectsSection({ userId }: { userId: number }) {
  const projects = useProjects();
  const [deleting, setDeleting] = React.useState<ProjectSummary | null>(null);
  const owned = (projects.data ?? []).filter((p) => p.owner_id === userId);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Projects you own</CardTitle>
        <CardDescription>Deleting a project removes it for every member of the team.</CardDescription>
      </CardHeader>
      <CardContent>
        {projects.isLoading ? (
          <div className="grid gap-2" aria-busy>
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-9 w-full" />
          </div>
        ) : projects.isError ? (
          <ErrorState error={projects.error} onRetry={() => projects.refetch()} title="Couldn't load your projects" />
        ) : owned.length === 0 ? (
          <p className="text-[13px] text-muted-foreground">You do not own any projects.</p>
        ) : (
          <ul className="grid" aria-label="Projects you own">
            {owned.map((p) => (
              <li key={p.id} className="flex items-center justify-between gap-3 border-t border-foreground/10 py-2.5 first:border-t-0">
                <span className="min-w-0 truncate text-sm">{p.title}</span>
                <Button write variant="outline" size="sm" className="shrink-0" onClick={() => setDeleting(p)} aria-label={`Delete project ${p.title}`}>
                  <FolderX /> Delete project
                </Button>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
      <DeleteProjectDialog project={deleting} onOpenChange={(open) => !open && setDeleting(null)} />
    </Card>
  );
}

/* ---------- Delete my account ---------- */

function DeleteAccountDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const { logout } = useAuth();
  const [password, setPassword] = React.useState("");
  const [typed, setTyped] = React.useState("");
  const remove = useMutation({
    mutationFn: (pw: string) => api.account.remove(pw),
    onSuccess: () => {
      toast.success("Your account was deleted", { description: "Your projects and your data are gone. You have been signed out." });
      onOpenChange(false);
      logout(); // clears the token and the cached data, then opens the sign-in page
    },
  });
  const { reset } = remove;

  React.useEffect(() => {
    if (open) {
      setPassword("");
      setTyped("");
      reset();
    }
  }, [open, reset]);

  const wrongPassword = isApiError(remove.error, 403);
  const ready = password.length > 0 && typedConfirmMatches(typed, DELETE_ACCOUNT_PHRASE);

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (ready) remove.mutate(password);
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>Delete your account?</DialogTitle>
          <DialogDescription>
            This deletes your account, the projects you own (for their whole team) and your memberships. Your work in other
            teams&apos; projects stays there without your name. It cannot be undone: download your data first if you want a
            copy.
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="grid gap-4" noValidate>
          <Field label="Your password" htmlFor="delete-account-password" error={wrongPassword ? "Password is incorrect" : null}>
            <Input
              id="delete-account-password"
              type="password"
              autoComplete="current-password"
              maxLength={PASSWORD_MAX_CHARS}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              aria-invalid={wrongPassword}
              autoFocus
            />
          </Field>
          <Field label={<>Type &ldquo;{DELETE_ACCOUNT_PHRASE}&rdquo; to confirm</>} htmlFor="delete-account-confirm">
            <Input id="delete-account-confirm" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />
          </Field>
          {remove.isError && !wrongPassword && (
            <p role="alert" className="text-xs text-destructive">
              Could not delete your account: {errorText(remove.error)}
            </p>
          )}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="destructive" disabled={!ready} loading={remove.isPending}>
              Delete my account
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function DeleteAccountSection() {
  const [open, setOpen] = React.useState(false);
  return (
    <Card className="border-destructive/30 bg-destructive/[0.03]">
      <CardHeader>
        <CardTitle className="text-destructive">Delete my account</CardTitle>
        <CardDescription>Removes your account and the projects you own. You will be asked for your password.</CardDescription>
      </CardHeader>
      <CardContent>
        <Button write variant="destructive" onClick={() => setOpen(true)}>
          <UserX /> Delete my account
        </Button>
      </CardContent>
      <DeleteAccountDialog open={open} onOpenChange={setOpen} />
    </Card>
  );
}

const SECTIONS = [
  { id: "account", label: "Account" },
  { id: "ai-key", label: "AI model key" },
  { id: "my-data", label: "Your data" },
  { id: "projects", label: "Projects you own" },
  { id: "delete-account", label: "Delete account" },
] as const;

/**
 * The sections as a list beside them on wide screens (sticky, marks the one in view without changing any widths) and a row of chips above them
 * on narrow ones. Plain anchor links: they work without JS and keep the URL hash.
 */
function SectionNav() {
  const [current, setCurrent] = React.useState<string>(SECTIONS[0].id);
  React.useEffect(() => {
    // The section in view is the last one whose top has passed 30% of the screen; at the very bottom of the page it
    // is the last section, however short. Measured on scroll, once per frame.
    let raf = 0;
    const measure = () => {
      raf = 0;
      const els = SECTIONS.map((s) => document.getElementById(s.id)).filter((e): e is HTMLElement => !!e);
      if (!els.length) return;
      const atBottom = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 2;
      const line = window.innerHeight * 0.3;
      const passed = els.filter((e) => e.getBoundingClientRect().top <= line);
      const next = atBottom ? els[els.length - 1] : (passed[passed.length - 1] ?? els[0]);
      setCurrent(next.id);
    };
    const onScroll = () => {
      if (!raf) raf = requestAnimationFrame(measure);
    };
    measure();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    return () => {
      if (raf) cancelAnimationFrame(raf);
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
    };
  }, []);
  return (
    <nav aria-label="Settings sections" className="lg:sticky lg:top-24 lg:self-start">
      <ul className="-mx-1 -my-1 flex gap-1 overflow-x-auto p-1 [scrollbar-width:none] lg:my-0 lg:mx-0 lg:grid lg:overflow-visible lg:px-0 [&::-webkit-scrollbar]:hidden">
        {SECTIONS.map((s) => (
          <li key={s.id} className="shrink-0">
            <a
              href={`#${s.id}`}
              aria-current={current === s.id ? "location" : undefined}
              onClick={() => setCurrent(s.id)}
              className={cn(
                "relative block rounded-md px-3 py-1.5 text-[13px] whitespace-nowrap text-muted-foreground transition-colors outline-none hover:bg-accent/70 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring max-lg:border",
                current === s.id && "bg-accent/60 text-foreground lg:before:absolute lg:before:inset-y-1.5 lg:before:-left-px lg:before:w-0.5 lg:before:rounded-full lg:before:bg-foreground",
                s.id === "delete-account" && "lg:mt-3",
              )}
            >
              {s.label}
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}

export default function SettingsPage() {
  const { user } = useAuth();
  if (!user) return null; // RequireAuth shows the sign-in page first
  return (
    <div className="mx-auto w-full max-w-5xl px-4 py-6 sm:px-6 lg:py-10">
      <PageHeader title="Settings" description="Your account, your AI model key and your data." />
      <div className="mt-8 grid gap-6 lg:grid-cols-[11rem_minmax(0,1fr)] lg:gap-10">
      <SectionNav />
      <div className="grid max-w-3xl gap-2">
        <Card id="account" className="scroll-mt-24">
          <CardHeader>
            <CardTitle>Account</CardTitle>
          </CardHeader>
          <CardContent>
            <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-1.5 text-sm">
              <dt className="text-muted-foreground">Name</dt>
              <dd className="truncate">{user.name}</dd>
              <dt className="text-muted-foreground">Email</dt>
              <dd className="truncate">{user.email}</dd>
              <dt className="text-muted-foreground">Role</dt>
              <dd className="capitalize">{user.role}</dd>
            </dl>
          </CardContent>
        </Card>
        <Card id="ai-key" className="scroll-mt-24">
          <CardHeader>
            <CardTitle>AI model key</CardTitle>
            <CardDescription>
              Bring your own Claude, OpenAI or Gemini key to run the agents live on your projects. Without one, agent actions replay recorded
              real runs; the trained models, search and ranking always run live.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <AiKeyForm />
          </CardContent>
        </Card>
        <div id="my-data" className="scroll-mt-24">
          <ExportSection />
        </div>
        <div id="projects" className="scroll-mt-24">
          <ProjectsSection userId={user.id} />
        </div>
        <div id="delete-account" className="mt-4 scroll-mt-24">
          <DeleteAccountSection />
        </div>
      </div>
      </div>
    </div>
  );
}
