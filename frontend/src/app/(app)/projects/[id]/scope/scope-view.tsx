"use client";

/** Scope tab: current scope document, editor, version history, Scope Refiner proposals and the novelty card. */

import * as React from "react";
import { useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, History, PencilLine, Sparkles, Target, UserRound } from "lucide-react";
import { toast } from "sonner";
import { useProjectId } from "@/components/project/use-project-id";
import { NoveltyCard } from "@/components/ml/novelty-card";
import { ScopeDocument } from "@/components/scope/scope-document";
import { ScopeEditor } from "@/components/scope/scope-editor";
import { ScopeProposalReview } from "@/components/scope/scope-proposal-review";
import { VersionHistory } from "@/components/scope/version-history";
import { PredictedLabels } from "@/components/trained/predicted-labels";
import { EmptyState, ErrorState } from "@/components/states";
import { DEFAULT_TASKS, useRunAgent } from "@/components/trace/use-run-agent";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api } from "@/lib/api";
import { qk, useProject } from "@/lib/queries";
import type { ScopeFields, ScopeProposal, ScopeVersion } from "@/lib/types";
import { formatDateTime } from "@/lib/utils";

const BLANK: ScopeFields = {
  problem_statement: "",
  objectives: [],
  in_scope: [],
  out_of_scope: [],
  deliverables: [],
  success_metrics: [],
  risks: [],
  feasibility_score: 50,
  feasibility_notes: "",
};

function pickCurrent(versions: ScopeVersion[]): ScopeVersion | null {
  return versions.find((v) => v.accepted) ?? versions[0] ?? null;
}

function ScopeSkeleton() {
  return (
    <div className="grid gap-4">
      <div className="grid gap-4 lg:grid-cols-3">
        <Skeleton className="h-40 rounded-xl lg:col-span-2" />
        <Skeleton className="h-40 rounded-xl" />
      </div>
      <Skeleton className="h-48 rounded-xl" />
      <div className="grid gap-4 md:grid-cols-2">
        <Skeleton className="h-36 rounded-xl" />
        <Skeleton className="h-36 rounded-xl" />
      </div>
    </div>
  );
}

export function ScopeView() {
  const id = useProjectId();
  const params = useSearchParams();
  const focusProposal = Number(params.get("proposal")) || null;
  const qc = useQueryClient();
  const runner = useRunAgent(id);
  const [editing, setEditing] = React.useState(false);
  const [tab, setTab] = React.useState("current");

  const versions = useQuery({ queryKey: qk.scope(id), queryFn: () => api.scope.list(id) });
  const project = useProject(id);
  const projectText = [project.data?.title, project.data?.idea].filter(Boolean).join(". ");
  const proposals = useQuery({ queryKey: qk.proposals(id), queryFn: () => api.proposals.list(id) });

  const save = useMutation({
    mutationFn: (fields: ScopeFields) => api.scope.create(id, fields),
    onSuccess: (v) => {
      toast.success(`Saved as version ${v.version}`);
      setEditing(false);
      qc.invalidateQueries({ queryKey: ["project", id] });
      qc.invalidateQueries({ queryKey: qk.projects });
    },
    onError: (e) => toast.error("Could not save scope", { description: e.message }),
  });

  const drafts = (proposals.data ?? []).filter((p): p is ScopeProposal => p.kind === "scope" && p.status === "draft");
  const list = versions.data ?? [];
  const current = pickCurrent(list);

  const refine = () => runner.runSpecialist("scope", DEFAULT_TASKS.scope);

  const header = (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <div>
        <h2 className="text-base font-semibold tracking-tight">Project scope</h2>
        {current ? (
          <p className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
            Version {current.version}
            <span aria-hidden>·</span>
            {current.created_by === "user" ? <UserRound className="size-3" /> : <Bot className="size-3" />}
            {current.created_by === "user" ? "edited by your team" : "written by the Scope Refiner"}
            <span aria-hidden>·</span>
            {formatDateTime(current.created_at)}
            {current.accepted ? <Badge variant="success">Accepted</Badge> : <Badge variant="warning">Not accepted</Badge>}
          </p>
        ) : (
          <p className="mt-0.5 text-xs text-muted-foreground">No scope yet</p>
        )}
      </div>
      <div className="flex flex-wrap gap-2">
        {current && !editing && (
          <Button write variant="outline" size="sm" onClick={() => setEditing(true)}>
            <PencilLine /> Edit scope
          </Button>
        )}
        <Button size="sm" onClick={refine} loading={runner.isRunning}>
          {!runner.isRunning && <Sparkles />} Refine scope
        </Button>
      </div>
    </div>
  );

  let body: React.ReactNode;
  if (versions.isLoading) body = <ScopeSkeleton />;
  else if (versions.isError) body = <ErrorState error={versions.error} onRetry={() => versions.refetch()} title="Couldn't load the scope" />;
  else if (editing || (!current && tab === "write")) {
    body = (
      <Card>
        <CardHeader>
          <CardTitle>{current ? `Edit scope (creates version ${(list[0]?.version ?? 0) + 1})` : "Write the scope yourself"}</CardTitle>
        </CardHeader>
        <CardContent>
          <ScopeEditor
            initial={current ?? BLANK}
            submitLabel="Save new version"
            pending={save.isPending}
            onCancel={() => {
              setEditing(false);
              setTab("current");
            }}
            onSubmit={(f) => save.mutate(f)}
          />
        </CardContent>
      </Card>
    );
  } else if (!current) {
    body = drafts.length ? null : (
      <EmptyState
        icon={Target}
        title="No scope yet"
        description="The Scope Refiner turns your idea into a SMART problem statement, objectives, deliverables, risks and a feasibility score. You approve it before anything is saved."
        action={
          <div className="flex flex-wrap justify-center gap-2">
            <Button onClick={refine} loading={runner.isRunning}>
              {!runner.isRunning && <Sparkles />} Refine scope with AI
            </Button>
            <Button variant="outline" onClick={() => setTab("write")}>
              <PencilLine /> Write it yourself
            </Button>
          </div>
        }
      />
    );
  } else {
    body = (
      <Tabs value={tab === "write" ? "current" : tab} onValueChange={setTab}>
        <TabsList>
          <TabsTrigger value="current">
            <Target /> Current scope
          </TabsTrigger>
          <TabsTrigger value="history">
            <History /> History ({list.length})
          </TabsTrigger>
        </TabsList>
        <TabsContent value="current" className="mt-4">
          <ScopeDocument scope={current} />
        </TabsContent>
        <TabsContent value="history" className="mt-4">
          <VersionHistory versions={list} />
        </TabsContent>
      </Tabs>
    );
  }

  return (
    <div className="grid gap-6">
      {header}
      <PredictedLabels model="research_area" text={projectText} />
      {proposals.isError && (
        <ErrorState error={proposals.error} onRetry={() => proposals.refetch()} title="Couldn't load proposals" className="py-6" />
      )}
      {drafts.length > 0 && !editing && (
        <div className="grid gap-4">
          {drafts.map((p) => (
            <ScopeProposalReview key={p.id} projectId={id} proposal={p} current={current} highlighted={focusProposal === p.id} />
          ))}
        </div>
      )}
      {body}
      {current && !editing && <NoveltyCard projectId={id} />}
      {runner.drawer}
    </div>
  );
}
