"use client";

/**
 * Settings: your account, "Download my data" (GET /api/account/export), deleting a project you own
 * (DELETE /api/projects/{id}, confirmed by typing its name) and "Delete my account" (DELETE /api/account, confirmed
 * by your password and a typed phrase; then you are signed out). Reached from the account menu.
 */

import * as React from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Download, FolderX, UserX } from "lucide-react";
import { toast } from "sonner";
import { ErrorState, PageHeader } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { downloadMyData, typedConfirmMatches } from "@/lib/account";
import { api, isApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { DELETE_ACCOUNT_PHRASE, PASSWORD_MAX_CHARS } from "@/lib/limits";
import { qk, useProjects } from "@/lib/queries";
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

function DeleteProjectDialog({ project, onOpenChange }: { project: ProjectSummary | null; onOpenChange: (open: boolean) => void }) {
  const [typed, setTyped] = React.useState("");
  const qc = useQueryClient();
  // The last project shown, so the text does not go blank while the dialog animates closed.
  const shown = React.useRef<ProjectSummary | null>(null);
  if (project) shown.current = project;
  const remove = useMutation({
    mutationFn: (id: number) => api.projects.remove(id),
    onSuccess: (_data, id) => {
      qc.removeQueries({ queryKey: qk.project(id) });
      qc.invalidateQueries({ queryKey: qk.projects });
      toast.success("Project deleted");
    },
  });
  const { reset } = remove;

  React.useEffect(() => {
    setTyped("");
    reset();
  }, [project, reset]);

  const matches = !!project && typedConfirmMatches(typed, project.title);

  function submit(e: React.FormEvent) {
    e.preventDefault();
    // Closing goes with this call only: a delete that finishes after Cancel cannot close a dialog opened since.
    if (project && matches) remove.mutate(project.id, { onSuccess: () => onOpenChange(false) });
  }

  return (
    <Dialog open={!!project} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>Delete this project?</DialogTitle>
          <DialogDescription>
            This deletes <strong className="font-medium text-foreground">{shown.current?.title}</strong> for the whole team: its
            scope, datasets, plan, submissions, reviews, chat and agent runs. It cannot be undone.
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="grid gap-4" noValidate>
          <Field label="Type the project name to confirm" htmlFor="delete-project-name">
            <Input id="delete-project-name" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" autoFocus />
          </Field>
          {remove.isError && (
            <p role="alert" className="text-xs text-destructive">
              Could not delete the project: {errorText(remove.error)}
            </p>
          )}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="destructive" disabled={!matches} loading={remove.isPending}>
              Delete project
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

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
                <Button variant="outline" size="sm" className="shrink-0" onClick={() => setDeleting(p)} aria-label={`Delete project ${p.title}`}>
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
    <Card>
      <CardHeader>
        <CardTitle>Delete my account</CardTitle>
        <CardDescription>Removes your account and the projects you own. You will be asked for your password.</CardDescription>
      </CardHeader>
      <CardContent>
        <Button variant="destructive" onClick={() => setOpen(true)}>
          <UserX /> Delete my account
        </Button>
      </CardContent>
      <DeleteAccountDialog open={open} onOpenChange={setOpen} />
    </Card>
  );
}

export default function SettingsPage() {
  const { user } = useAuth();
  if (!user) return null; // RequireAuth shows the sign-in page first
  return (
    <div className="mx-auto w-full max-w-3xl px-4 py-6 sm:px-6 lg:py-10">
      <PageHeader title="Settings" description="Your account and your data." />
      <div className="mt-8 grid gap-2">
        <Card>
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
        <ExportSection />
        <ProjectsSection userId={user.id} />
        <DeleteAccountSection />
      </div>
    </div>
  );
}
