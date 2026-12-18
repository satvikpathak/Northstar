"use client";

/** New project dialog: checks the form, creates the project (api.projects.create) and opens it. */

import * as React from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";
import { qk, useChecklists } from "@/lib/queries";
import type { ProjectInput } from "@/lib/types";
import { addDays, startOfToday, toISODate } from "@/lib/utils";
import { GITHUB_REPO_PATTERN, IDEA_MIN_CHARS } from "@/lib/limits";
import { startRouteProgress } from "@/lib/route-progress";

const initial = () => ({
  title: "",
  idea: "",
  course: "",
  domain: "",
  team_size: "2",
  weekly_hours: "10",
  start_date: toISODate(startOfToday()),
  deadline: toISODate(addDays(startOfToday(), 98)),
  github_url: "",
  checklist_id: "",
});

export function NewProjectDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const [form, setForm] = React.useState(initial);
  const [touched, setTouched] = React.useState(false);
  const checklists = useChecklists();
  const router = useRouter();
  const qc = useQueryClient();

  React.useEffect(() => {
    if (open) {
      setForm(initial());
      setTouched(false);
    }
  }, [open]);

  React.useEffect(() => {
    if (!form.checklist_id && checklists.data?.length) {
      const def = checklists.data.find((c) => c.is_default) ?? checklists.data[0];
      setForm((f) => ({ ...f, checklist_id: String(def.id) }));
    }
  }, [checklists.data, form.checklist_id]);

  const errors = {
    title: !form.title.trim() ? "Give your project a working title" : null,
    idea: form.idea.trim().length < IDEA_MIN_CHARS ? "Describe the idea in at least a sentence or two" : null,
    deadline: form.deadline <= form.start_date ? "Deadline must be after the start date" : null,
    github_url:
      form.github_url && !GITHUB_REPO_PATTERN.test(form.github_url.trim())
        ? "Use a link like https://github.com/team/repo"
        : null,
  };
  const invalid = Object.values(errors).some(Boolean);

  const create = useMutation({
    mutationFn: (input: ProjectInput) => api.projects.create(input),
    onSuccess: (project) => {
      qc.invalidateQueries({ queryKey: qk.projects });
      toast.success("Project created", { description: "Next: let the Scope Refiner sharpen your idea." });
      onOpenChange(false);
      startRouteProgress();
      router.push(`/projects/${project.id}`);
    },
    onError: (err) => toast.error("Could not create project", { description: err.message }),
  });

  function submit(e: React.FormEvent) {
    e.preventDefault();
    setTouched(true);
    if (invalid) return;
    create.mutate({
      title: form.title.trim(),
      idea: form.idea.trim(),
      course: form.course.trim() || undefined,
      domain: form.domain.trim() || undefined,
      team_size: Number(form.team_size) || 1,
      weekly_hours: Number(form.weekly_hours) || 8,
      start_date: form.start_date,
      deadline: form.deadline,
      github_url: form.github_url.trim() || null,
      checklist_id: form.checklist_id ? Number(form.checklist_id) : null,
    });
  }

  const set = (k: keyof ReturnType<typeof initial>) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));
  const err = (k: keyof typeof errors) => (touched ? errors[k] : null);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>New project</DialogTitle>
          <DialogDescription>A rough idea is enough. The agents will help you sharpen the scope and plan.</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="grid gap-4" noValidate>
          <Field label="Title" htmlFor="np-title" error={err("title")}>
            <Input id="np-title" value={form.title} onChange={set("title")} placeholder="e.g. Sign language captions for classrooms" aria-invalid={!!err("title")} autoFocus />
          </Field>
          <Field label="Idea" htmlFor="np-idea" error={err("idea")} hint="What problem, for whom, and roughly how?">
            <Textarea id="np-idea" rows={4} value={form.idea} onChange={set("idea")} aria-invalid={!!err("idea")} placeholder="We want to build…" />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Course" htmlFor="np-course">
              <Input id="np-course" value={form.course} onChange={set("course")} placeholder="e.g. Capstone, ML course, hackathon" />
            </Field>
            <Field label="Domain" htmlFor="np-domain">
              <Input id="np-domain" value={form.domain} onChange={set("domain")} placeholder="Computer vision" />
            </Field>
            <Field label="Team size" htmlFor="np-team">
              <Input id="np-team" type="number" min={1} max={8} value={form.team_size} onChange={set("team_size")} />
            </Field>
            <Field label="Hours per person per week" htmlFor="np-hours">
              <Input id="np-hours" type="number" min={1} max={60} value={form.weekly_hours} onChange={set("weekly_hours")} />
            </Field>
            <Field label="Start date" htmlFor="np-start">
              <Input id="np-start" type="date" value={form.start_date} onChange={set("start_date")} />
            </Field>
            <Field label="Deadline" htmlFor="np-deadline" error={err("deadline")}>
              <Input id="np-deadline" type="date" value={form.deadline} onChange={set("deadline")} aria-invalid={!!err("deadline")} />
            </Field>
            <Field label="GitHub repository (optional)" htmlFor="np-gh" error={err("github_url")} hint="Used by autonomous check-ins and reviews.">
              <Input id="np-gh" type="url" value={form.github_url} onChange={set("github_url")} placeholder="https://github.com/team/repo" aria-invalid={!!err("github_url")} />
            </Field>
            <Field label="Review checklist" htmlFor="np-checklist">
              <Select value={form.checklist_id} onValueChange={(v) => setForm((f) => ({ ...f, checklist_id: v }))} disabled={checklists.isLoading}>
                <SelectTrigger id="np-checklist">
                  <SelectValue placeholder={checklists.isLoading ? "Loading…" : "Choose a checklist"} />
                </SelectTrigger>
                <SelectContent>
                  {checklists.data?.map((c) => (
                    <SelectItem key={c.id} value={String(c.id)}>
                      {c.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
          </div>
          <DialogFooter className="pt-2">
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" loading={create.isPending}>
              Create project
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
