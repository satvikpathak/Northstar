"use client";

/** ML evaluation page: results of evals/run_evals.py (useEvals) plus the trained models section. */

import type { ReactNode } from "react";
import { Bar, BarChart, Cell, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { FlaskConical } from "lucide-react";
import { EmptyState, ErrorState, PageHeader } from "@/components/states";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ModelsSection } from "@/components/trained/models-section";
import { useEvals, type EvalResults, type EvidenceConfig, type MlParameter } from "@/lib/ml";

const METHOD_LABELS: Record<string, string> = {
  random: "Random order",
  popularity_only: "Popularity only",
  metadata_prior_only: "Metadata prior only",
  bm25_only: "BM25 only",
  hash_embeddings_only: "Hashed bag-of-words",
  bge_embeddings_only: "bge-small embeddings",
  hybrid_hash_encoder: "Hybrid (hashed words)",
  hybrid_bge: "Hybrid (bge-small)",
};

const n = (x: number | null | undefined) => (x == null ? "-" : x.toFixed(2));

function RerankerChart({ summary }: { summary: Record<string, { "ndcg@5": number }> }) {
  const data = Object.entries(summary).map(([k, v]) => ({ key: k, name: METHOD_LABELS[k] ?? k, value: v["ndcg@5"] }));
  return (
    <div className="h-72 w-full" role="img" aria-label={data.map((d) => `${d.name}: ${d.value}`).join(", ")}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ top: 4, right: 40, bottom: 4, left: 8 }}>
          <XAxis type="number" domain={[0, 1]} hide />
          <YAxis type="category" dataKey="name" width={150} tickLine={false} axisLine={false} tick={{ fill: "var(--muted-foreground)", fontSize: 12 }} />
          <Tooltip
            cursor={{ fill: "var(--muted)" }}
            contentStyle={{ background: "var(--popover)", border: "1px solid var(--border)", borderRadius: 8, fontSize: 12, color: "var(--popover-foreground)" }}
            formatter={(v) => [Number(v).toFixed(3), "nDCG@5"]}
          />
          <Bar dataKey="value" radius={[0, 4, 4, 0]} barSize={16}>
            {data.map((d) => (
              <Cell key={d.key} fill={d.key.startsWith("hybrid_bge") ? "var(--primary)" : "var(--muted-foreground)"} fillOpacity={d.key === "hybrid_bge" ? 1 : 0.45} />
            ))}
            <LabelList dataKey="value" position="right" formatter={(v) => Number(v).toFixed(2)} style={{ fill: "var(--foreground)", fontSize: 12 }} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

function EvalBody({ data }: { data: EvalResults }) {
  const r = data.reranker;
  const e = data.evidence;
  const p = data.prior;
  const configs = e ? e.chunk_sizes.map((k) => [k, e[k] as EvidenceConfig] as const) : [];
  return (
    <div className="grid gap-6">
      {r && (
        <Card>
          <CardHeader>
            <CardTitle>Dataset and paper reranking</CardTitle>
            <CardDescription>
              {r.ideas} project ideas, {r.candidates} real candidates from Hugging Face Hub and OpenAlex searches, labelled by hand
              ({r.label_counts.relevant} relevant, {r.label_counts.partly} partly, {r.label_counts.not_relevant} not relevant).
              Default weights {r.default_weights.semantic}/{r.default_weights.bm25}/{r.default_weights.prior} (semantic/BM25/prior) were
              chosen by a sweep on this same gold set, so the hybrid row below is in-sample. Held-out estimate (weights chosen
              leave-one-idea-out): nDCG@5 {n(r.weight_selection_cv["ndcg@5"])}. The a-priori weights{" "}
              {r.apriori_weights.weights.semantic}/{r.apriori_weights.weights.bm25}/{r.apriori_weights.weights.prior} score{" "}
              {n(r.apriori_weights["ndcg@5"])}.
            </CardDescription>
          </CardHeader>
          <CardContent className="grid gap-4">
            <RerankerChart summary={r.summary} />
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Method</TableHead>
                    <TableHead className="text-right">nDCG@5</TableHead>
                    <TableHead className="text-right">Recall@5</TableHead>
                    <TableHead className="text-right">Precision@5</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {Object.entries(r.summary).map(([k, v]) => (
                    <TableRow key={k}>
                      <TableCell>{METHOD_LABELS[k] ?? k}</TableCell>
                      <TableCell className="text-right font-mono tabular-nums">{n(v["ndcg@5"])}</TableCell>
                      <TableCell className="text-right font-mono tabular-nums">{n(v["recall@5"])}</TableCell>
                      <TableCell className="text-right font-mono tabular-nums">{n(v["precision@5"])}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </CardContent>
        </Card>
      )}

      {e && (
        <Card>
          <CardHeader>
            <CardTitle>Evidence retrieval for the reviewer</CardTitle>
            <CardDescription>{e.task} {e.note}</CardDescription>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Chunking</TableHead>
                  <TableHead className="text-right">Chance R@1</TableHead>
                  <TableHead className="text-right">BM25 R@1</TableHead>
                  <TableHead className="text-right">Embeddings R@1</TableHead>
                  <TableHead className="text-right">Hybrid R@1</TableHead>
                  <TableHead className="text-right">Chance R@3</TableHead>
                  <TableHead className="text-right">BM25 R@3</TableHead>
                  <TableHead className="text-right">Hybrid R@3</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {configs.map(([k, c]) =>
                  typeof c === "object" && c ? (
                    <TableRow key={k}>
                      <TableCell>
                        {c.chunk_words} words{c.production ? " (production)" : ""} ({n(c.mean_chunks_per_submission)} chunks/report,{" "}
                        {c.queries} queries)
                      </TableCell>
                      <TableCell className="text-right font-mono tabular-nums">{n(c.chance["r@1"])}</TableCell>
                      <TableCell className="text-right font-mono tabular-nums">{n(c.bm25["r@1"])}</TableCell>
                      <TableCell className="text-right font-mono tabular-nums">{n(c.embeddings["r@1"])}</TableCell>
                      <TableCell className="text-right font-mono tabular-nums">{n(c.hybrid["r@1"])}</TableCell>
                      <TableCell className="text-right font-mono tabular-nums">{n(c.chance["r@3"])}</TableCell>
                      <TableCell className="text-right font-mono tabular-nums">{n(c.bm25["r@3"])}</TableCell>
                      <TableCell className="text-right font-mono tabular-nums">{n(c.hybrid["r@3"])}</TableCell>
                    </TableRow>
                  ) : null,
                )}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      {p && (
        <Card>
          <CardHeader>
            <CardTitle>Checklist pre-classifier (no LLM)</CardTitle>
            <CardDescription>
              {p.task} Synthetic reports written by the team. Shipped: {p.configured.variant} with thresholds{" "}
              {p.configured.prior_met_at}/{p.configured.prior_missing_below}. {p.variant_selection_nested_cv.note}
            </CardDescription>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Variant (leave-one-report-out)</TableHead>
                  <TableHead className="text-right">Accuracy</TableHead>
                  <TableHead className="text-right">Macro-F1</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                <TableRow>
                  <TableCell>Majority class ({p.majority_baseline.label})</TableCell>
                  <TableCell className="text-right font-mono tabular-nums">{n(p.majority_baseline.accuracy)}</TableCell>
                  <TableCell className="text-right font-mono tabular-nums">{n(p.majority_baseline.macro_f1)}</TableCell>
                </TableRow>
                {Object.entries(p.leave_one_submission_out).map(([k, v]) => (
                  <TableRow key={k}>
                    <TableCell>{k}</TableCell>
                    <TableCell className="text-right font-mono tabular-nums">{n(v.accuracy)}</TableCell>
                    <TableCell className="text-right font-mono tabular-nums">{n(v.macro_f1)}</TableCell>
                  </TableRow>
                ))}
                <TableRow>
                  <TableCell>Variant chosen inside each fold (nested)</TableCell>
                  <TableCell className="text-right font-mono tabular-nums">{n(p.variant_selection_nested_cv.accuracy)}</TableCell>
                  <TableCell className="text-right font-mono tabular-nums">{n(p.variant_selection_nested_cv.macro_f1)}</TableCell>
                </TableRow>
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      <div className="grid gap-4 md:grid-cols-3">
        {data.novelty && (
          <Card className="p-4">
            <p className="text-sm font-medium">Novelty bands (within field)</p>
            <p className="mt-1 text-xs text-muted-foreground">
              Same-task papers vs same-field different-task papers ({data.novelty.papers.near_duplicate} vs{" "}
              {data.novelty.papers.same_field_different} real OpenAlex papers, {data.novelty.ideas} ideas): AUC {n(data.novelty.auc_idea_level)} per idea,{" "}
              {n(data.novelty.auc_paper_level_mean)} per paper; one cut fitted leave-one-idea-out is right {n(data.novelty.loo_cut_accuracy)}{" "}
              of the time. Medium means the score cannot tell.
            </p>
          </Card>
        )}
        {data.similar_projects && (
          <Card className="p-4">
            <p className="text-sm font-medium">Similar projects</p>
            <p className="mt-1 text-xs text-muted-foreground">
              {data.similar_projects.duplicates} duplicates in {data.similar_projects.pairs} pairs: AUC {n(data.similar_projects.auc)},
              precision {n(data.similar_projects.precision)}, recall {n(data.similar_projects.recall)} at {data.similar_projects.threshold}.
            </p>
          </Card>
        )}
        {data.llm_reviewer && (
          <Card className="p-4">
            <p className="text-sm font-medium">LLM reviewer agreement</p>
            <p className="mt-1 text-xs text-muted-foreground">
              {data.llm_reviewer.skipped
                ? data.llm_reviewer.message
                : (["prior_hidden", "prior_shown"] as const)
                    .map((k) => {
                      const c = data.llm_reviewer?.[k];
                      return c?.skipped || !c
                        ? `${k}: not run`
                        : `${k}: vs gold ${n(c.llm_vs_gold?.accuracy)}, vs ML prior ${n(c.llm_vs_prior_agreement)}`;
                    })
                    .join("; ")}
            </p>
          </Card>
        )}
      </div>
      <p className="text-xs text-muted-foreground">
        Generated {data.generated_at} with {data.model} (commit {data.commit}) by evals/run_evals.py. Raw numbers in evals/results/.
      </p>
    </div>
  );
}

function ParametersCard({ params }: { params: MlParameter[] }) {
  return (
    <Card data-testid="ml-parameters">
      <CardHeader>
        <CardTitle>Current retrieval and ranking parameters</CardTitle>
        <CardDescription>
          Live values from the running API. Change one in backend/app/config.py (or set its environment variable) and
          restart the API; the next request uses it. Evaluation numbers above were measured with the defaults.
        </CardDescription>
      </CardHeader>
      <CardContent className="overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Setting</TableHead>
              <TableHead className="text-right">Value</TableHead>
              <TableHead>Meaning</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {params.map((p) => (
              <TableRow key={p.name}>
                <TableCell className="font-mono text-xs">{p.env}</TableCell>
                <TableCell className="text-right font-mono text-xs">
                  {p.value == null ? "auto" : String(p.value)}
                  {p.value !== p.default && <span className="ml-1 text-amber-600">(default {String(p.default ?? "auto")})</span>}
                </TableCell>
                <TableCell className="text-[13px] text-muted-foreground">{p.description}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}

export default function EvalsPage() {
  const q = useEvals();
  let body: ReactNode;
  if (q.isLoading) body = <Skeleton className="h-96 rounded-xl" />;
  else if (q.isError) body = <ErrorState error={q.error} onRetry={() => q.refetch()} title="Couldn't load the evaluation" />;
  else if (!q.data?.available)
    body = <EmptyState icon={FlaskConical} title="No evaluation yet" description={q.data?.message ?? "Run evals/run_evals.py."} />;
  else body = <EvalBody data={q.data} />;
  return (
    <div className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 lg:py-10">
      <PageHeader
        title="ML evaluation"
        description="How well ProjectPilot's own models (a local bge-small embedding model plus BM25 and simple classifiers) do on hand-labelled gold sets."
        className="mb-8"
      />
      {body}
      {q.data?.parameters && q.data.parameters.length > 0 && (
        <div className="mt-6">
          <ParametersCard params={q.data.parameters} />
        </div>
      )}
      <section id="models" className="mt-10 grid gap-4 scroll-mt-20">
        <h2 className="text-lg font-semibold tracking-tight">Models we trained</h2>
        <ModelsSection />
      </section>
    </div>
  );
}
