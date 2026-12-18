"use client";

/** Reviews tab form: submit a PDF, a GitHub repo or a text update for review against a checklist. */

import * as React from "react";
import { FileText, GitBranch, ScrollText, Send, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { useChecklists } from "@/lib/queries";
import type { ProjectDetail, SubmissionInput } from "@/lib/types";
import { titleCase } from "@/lib/utils";
import { GITHUB_REPO_PATTERN, MAX_UPLOAD_MB } from "@/lib/limits";
import { STAGES } from "./review-bits";

type Kind = "pdf" | "github" | "text";

export function SubmitForm({
  project,
  busy,
  onSubmit,
}: {
  project: ProjectDetail;
  busy: boolean;
  onSubmit: (input: SubmissionInput, checklistId: number | null) => void;
}) {
  const checklists = useChecklists();
  const [kind, setKind] = React.useState<Kind>(project.github_url ? "github" : "pdf");
  const [file, setFile] = React.useState<File | null>(null);
  const [url, setUrl] = React.useState(project.github_url ?? "");
  const [text, setText] = React.useState("");
  const [title, setTitle] = React.useState("");
  const [stage, setStage] = React.useState<string>("midterm");
  const [milestone, setMilestone] = React.useState<string>("none");
  const [checklist, setChecklist] = React.useState<string>(project.checklist_id ? String(project.checklist_id) : "");
  const [touched, setTouched] = React.useState(false);

  React.useEffect(() => {
    if (!checklist && checklists.data?.length) {
      const def = checklists.data.find((c) => c.is_default) ?? checklists.data[0];
      setChecklist(String(def.id));
    }
  }, [checklists.data, checklist]);

  const error =
    kind === "pdf"
      ? !file
        ? "Choose a PDF to upload"
        : file.size > MAX_UPLOAD_MB * 1024 * 1024
          ? `The file is larger than ${MAX_UPLOAD_MB} MB`
          : null
      : kind === "github"
        ? !GITHUB_REPO_PATTERN.test(url.trim())
          ? "Use a link like https://github.com/team/repo"
          : null
        : text.trim().length < 50
          ? "Paste at least a paragraph (50+ characters)"
          : null;

  function submit(e: React.FormEvent) {
    e.preventDefault();
    setTouched(true);
    if (error) return;
    onSubmit(
      {
        kind,
        title: title.trim() || undefined,
        stage,
        milestone_id: milestone !== "none" ? Number(milestone) : null,
        file: kind === "pdf" ? file : null,
        url: kind === "github" ? url.trim() : undefined,
        text: kind === "text" ? text.trim() : undefined,
      },
      checklist ? Number(checklist) : null,
    );
  }

  const shownError = touched ? error : null;

  return (
    <form onSubmit={submit} className="grid gap-4" noValidate>
      <Tabs value={kind} onValueChange={(v) => { setKind(v as Kind); setTouched(false); }}>
        <TabsList className="grid w-full grid-cols-3" aria-label="Submission type">
          <TabsTrigger value="pdf"><Upload /> <span className="hidden sm:inline">Upload</span> PDF</TabsTrigger>
          <TabsTrigger value="github"><GitBranch /> GitHub <span className="hidden sm:inline">repo</span></TabsTrigger>
          <TabsTrigger value="text"><ScrollText /> <span className="hidden sm:inline">Paste</span> text</TabsTrigger>
        </TabsList>
        <TabsContent value="pdf" className="mt-4">
          <Field label="Report or slides (PDF)" htmlFor="sub-file" hint={`Up to ${MAX_UPLOAD_MB} MB. Text is extracted on the server.`} error={shownError}>
            <label
              htmlFor="sub-file"
              className="flex cursor-pointer flex-col items-center gap-1.5 rounded-lg border border-dashed px-4 py-6 text-center text-sm transition-colors hover:border-primary/40 hover:bg-accent/40 focus-within:ring-2 focus-within:ring-ring"
            >
              <FileText className="size-5 text-muted-foreground" />
              {file ? (
                <span className="font-medium">{file.name} <span className="font-normal text-muted-foreground">· {(file.size / 1024 / 1024).toFixed(1)} MB</span></span>
              ) : (
                <span className="text-muted-foreground">Click to choose a PDF</span>
              )}
              <input
                id="sub-file"
                type="file"
                accept="application/pdf,.pdf"
                className="sr-only"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              />
            </label>
          </Field>
        </TabsContent>
        <TabsContent value="github" className="mt-4">
          <Field label="Repository URL" htmlFor="sub-url" hint="The reviewer reads the README, file tree and recent commits." error={shownError}>
            <Input id="sub-url" type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://github.com/team/repo" aria-invalid={!!shownError} />
          </Field>
        </TabsContent>
        <TabsContent value="text" className="mt-4">
          <Field label="Progress update" htmlFor="sub-text" error={shownError}>
            <Textarea id="sub-text" rows={7} value={text} onChange={(e) => setText(e.target.value)} placeholder="What did you do since the last review? Paste report sections, results or notes." aria-invalid={!!shownError} />
          </Field>
        </TabsContent>
      </Tabs>

      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Title (optional)" htmlFor="sub-title" className="sm:col-span-2">
          <Input id="sub-title" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Midterm report v1" />
        </Field>
        <Field label="Stage" htmlFor="sub-stage">
          <Select value={stage} onValueChange={setStage}>
            <SelectTrigger id="sub-stage"><SelectValue /></SelectTrigger>
            <SelectContent>
              {STAGES.map((s) => (
                <SelectItem key={s} value={s}>{s === "any" ? "Any stage" : titleCase(s)}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        </Field>
        <Field label="Milestone (optional)" htmlFor="sub-ms">
          <Select value={milestone} onValueChange={setMilestone}>
            <SelectTrigger id="sub-ms"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="none">No specific milestone</SelectItem>
              {project.milestones.map((m) => (
                <SelectItem key={m.id} value={String(m.id)}>{m.key} · {m.title}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        </Field>
        <Field label="Checklist" htmlFor="sub-cl" className="sm:col-span-2">
          <Select value={checklist} onValueChange={setChecklist} disabled={checklists.isLoading}>
            <SelectTrigger id="sub-cl"><SelectValue placeholder={checklists.isLoading ? "Loading…" : "Choose a checklist"} /></SelectTrigger>
            <SelectContent>
              {checklists.data?.map((c) => (
                <SelectItem key={c.id} value={String(c.id)}>
                  {c.name} · {c.items.length} items
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </Field>
      </div>
      <Button write type="submit" loading={busy}>
        {!busy && <Send />} Submit and run the reviewer
      </Button>
    </form>
  );
}
