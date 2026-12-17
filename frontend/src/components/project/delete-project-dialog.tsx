"use client";

/**
 * DeleteProjectDialog: deletes a project (DELETE /api/projects/{id}) after its name is typed to confirm. Used from
 * Settings ("Projects you own") and from the project header. The server allows the owner or an admin.
 */

import * as React from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/ui/label";
import { typedConfirmMatches } from "@/lib/account";
import { api } from "@/lib/api";
import { qk } from "@/lib/queries";

export interface DeletableProject {
  id: number;
  title: string;
}

function errorText(err: unknown): string {
  return err instanceof Error ? err.message : "Something went wrong. Please try again.";
}

export function DeleteProjectDialog({
  project,
  onOpenChange,
  onDeleted,
}: {
  project: DeletableProject | null;
  onOpenChange: (open: boolean) => void;
  /** Called after the project was deleted (and the dialog asked to close). */
  onDeleted?: () => void;
}) {
  const [typed, setTyped] = React.useState("");
  const qc = useQueryClient();
  // The last project shown, so the text does not go blank while the dialog animates closed.
  const shown = React.useRef<DeletableProject | null>(null);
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
    if (project && matches)
      remove.mutate(project.id, {
        onSuccess: () => {
          onOpenChange(false);
          onDeleted?.();
        },
      });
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
