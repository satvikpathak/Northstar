"use client";

/** Project Datasets tab: datasets and papers saved by the Dataset Scout, with ML fit scores and status actions. */

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpen, Database, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { DatasetCard } from "@/components/datasets/dataset-card";
import { PaperList } from "@/components/datasets/paper-list";
import { useProjectId } from "@/components/project/use-project-id";
import { PredictedLabels } from "@/components/trained/predicted-labels";
import { EmptyState, ErrorState, SectionTitle } from "@/components/states";
import { DEFAULT_TASKS, useRunAgent } from "@/components/trace/use-run-agent";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api } from "@/lib/api";
import { useMlScores } from "@/lib/ml";
import { qk, useProject } from "@/lib/queries";
import type { DatasetCandidate, DatasetStatus, Paper } from "@/lib/types";

type Filter = "all" | DatasetStatus;

export default function DatasetsPage() {
  const id = useProjectId();
  const scores = useMlScores(id);
  const qc = useQueryClient();
  const runner = useRunAgent(id);
  const [filter, setFilter] = React.useState<Filter>("all");

  const datasets = useQuery({ queryKey: qk.datasets(id), queryFn: () => api.datasets.list(id) });
  const papers = useQuery({ queryKey: qk.papers(id), queryFn: () => api.papers.list(id) });
  const project = useProject(id);
  const projectText = [project.data?.title, project.data?.idea].filter(Boolean).join(". ");

  const refresh = () => {
    qc.invalidateQueries({ queryKey: qk.project(id) });
  };

  const setStatus = useMutation({
    mutationFn: ({ did, status }: { did: number; status: DatasetStatus }) => api.datasets.setStatus(id, did, status),
    onMutate: async ({ did, status }) => {
      await qc.cancelQueries({ queryKey: qk.datasets(id) });
      const prev = qc.getQueryData<DatasetCandidate[]>(qk.datasets(id));
      qc.setQueryData<DatasetCandidate[]>(qk.datasets(id), (old) => old?.map((d) => (d.id === did ? { ...d, status } : d)));
      return { prev };
    },
    onSuccess: (_d, { status }) => toast.success(status === "shortlisted" ? "Added to shortlist" : status === "rejected" ? "Dataset rejected" : "Dataset restored"),
    onError: (e, _v, ctx) => {
      if (ctx?.prev) qc.setQueryData(qk.datasets(id), ctx.prev);
      toast.error("Could not update dataset", { description: e.message });
    },
    onSettled: refresh,
  });

  const removeDataset = useMutation({
    mutationFn: (did: number) => api.datasets.remove(id, did),
    onSuccess: () => {
      toast.success("Dataset deleted");
      qc.invalidateQueries({ queryKey: qk.datasets(id) });
      refresh();
    },
    onError: (e) => toast.error("Could not delete dataset", { description: e.message }),
  });

  const removePaper = useMutation({
    mutationFn: (pid: number) => api.papers.remove(id, pid),
    onSuccess: () => {
      toast.success("Paper removed");
      qc.invalidateQueries({ queryKey: qk.papers(id) });
      refresh();
    },
    onError: (e) => toast.error("Could not remove paper", { description: e.message }),
  });

  const all = [...(datasets.data ?? [])].sort((a, b) => b.fit_score - a.fit_score);
  const counts = {
    all: all.length,
    shortlisted: all.filter((d) => d.status === "shortlisted").length,
    suggested: all.filter((d) => d.status === "suggested").length,
    rejected: all.filter((d) => d.status === "rejected").length,
  };
  const shown = filter === "all" ? all : all.filter((d) => d.status === filter);
  const paperList: Paper[] = [...(papers.data ?? [])].sort((a, b) => (b.cited_by ?? 0) - (a.cited_by ?? 0));
  const find = () => runner.runSpecialist("datasets", DEFAULT_TASKS.datasets);

  return (
    <div className="grid gap-8">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-base font-semibold tracking-tight">Datasets &amp; literature</h2>
          <p className="mt-0.5 text-xs text-muted-foreground">Found by the Dataset Scout. Every link is checked before it is saved.</p>
        </div>
        <Button size="sm" onClick={find} loading={runner.isRunning}>
          {!runner.isRunning && <Sparkles />} Find datasets
        </Button>
      </div>

      <PredictedLabels model="task_types" text={projectText} />

      <section aria-labelledby="ds-heading">
        {/* Fixed height: the filter tabs appear once data loads and must not push the list down. */}
        <div className="mb-3 flex flex-col gap-3 sm:min-h-9 sm:flex-row sm:items-center sm:justify-between">
          <h3 id="ds-heading" className="text-[13px] font-semibold tracking-tight text-muted-foreground uppercase">
            Datasets
          </h3>
          {all.length > 0 && (
            <Tabs value={filter} onValueChange={(v) => setFilter(v as Filter)}>
              <TabsList className="max-w-full overflow-x-auto">
                {(["all", "shortlisted", "suggested", "rejected"] as const).map((f) => (
                  <TabsTrigger key={f} value={f} className="capitalize">
                    {f} <span className="text-muted-foreground tabular-nums">{counts[f]}</span>
                  </TabsTrigger>
                ))}
              </TabsList>
            </Tabs>
          )}
        </div>
        {datasets.isLoading ? (
          <div className="grid gap-4 md:grid-cols-2">
            {Array.from({ length: 4 }).map((_, i) => (
              <Skeleton key={i} className="h-64 rounded-xl" />
            ))}
          </div>
        ) : datasets.isError ? (
          <ErrorState error={datasets.error} onRetry={() => datasets.refetch()} title="Couldn't load datasets" />
        ) : all.length === 0 ? (
          <EmptyState
            icon={Database}
            title="No datasets yet"
            description="Run the Dataset Scout to search Hugging Face, Kaggle, Zenodo and the literature. It verifies links and ranks each dataset by fit."
            action={
              <Button onClick={find} loading={runner.isRunning}>
                {!runner.isRunning && <Sparkles />} Find datasets
              </Button>
            }
          />
        ) : shown.length === 0 ? (
          <EmptyState title={`No ${filter} datasets`} description="Try another filter." className="py-8" />
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {shown.map((ds) => (
              <DatasetCard
                breakdown={scores.data?.datasets[String(ds.id)]}
                key={ds.id}
                ds={ds}
                pending={(setStatus.isPending && setStatus.variables?.did === ds.id) || (removeDataset.isPending && removeDataset.variables === ds.id)}
                onStatus={(status) => setStatus.mutate({ did: ds.id, status })}
                onDelete={() => removeDataset.mutate(ds.id)}
              />
            ))}
          </div>
        )}
      </section>

      <section>
        <SectionTitle>Related papers {papers.data ? `(${paperList.length})` : ""}</SectionTitle>
        {papers.isLoading ? (
          <div className="grid gap-2">
            {Array.from({ length: 3 }).map((_, i) => (
              <Skeleton key={i} className="h-24 rounded-xl" />
            ))}
          </div>
        ) : papers.isError ? (
          <ErrorState error={papers.error} onRetry={() => papers.refetch()} title="Couldn't load papers" />
        ) : paperList.length === 0 ? (
          <EmptyState icon={BookOpen} title="No papers yet" description="The Dataset Scout saves the most relevant prior work alongside datasets." className="py-8" />
        ) : (
          <PaperList papers={paperList} onDelete={(p) => removePaper.mutate(p.id)} />
        )}
      </section>
      {runner.drawer}
    </div>
  );
}
