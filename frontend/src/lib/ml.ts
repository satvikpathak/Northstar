"use client";

/* Client for ProjectPilot's own ML layer (local embedding model): insights, score breakdowns, evals. */
import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { request } from "./api";

export type NoveltyBand = "Low" | "Medium" | "High" | "Unknown";

export interface NearestWork {
  paper_id: number;
  title: string;
  url: string;
  year: number | null;
  similarity: number;
}

export interface SimilarProjectRef {
  id: number;
  title: string;
  similarity: number;
  shared_terms: string[];
}

export interface ProjectInsights {
  project_id: number;
  model: string;
  novelty: {
    band: NoveltyBand;
    score: number | null;
    closeness: number | null;
    max_similarity: number | null;
    top_k_mean: number | null;
    compared_with: number;
    thresholds: { low_at: number; high_below: number; top_k: number };
    /** From the shipped evaluation (evals/run_evals.py); null when none is shipped. */
    calibration?: { ideas: number } | null;
    method: string;
    note?: string;
  };
  nearest_works: NearestWork[];
  similar_projects: {
    threshold: number;
    /** Students get only this count: never titles, ids or similarity values of other teams' projects. */
    count: number;
    projects?: SimilarProjectRef[]; // staff only
  };
}

export interface ScoreBreakdown {
  score: number;
  fit_score: number;
  semantic: number;
  cosine: number;
  bm25: number;
  prior: number;
  prior_parts: Record<string, number | null>;
  weights: { semantic: number; bm25: number; prior: number };
  inputs: { llm_fit_score?: number; downloads?: number };
}

export interface MlScores {
  weights: { semantic: number; bm25: number; prior: number };
  /** True when the inputs changed since scoring; the server is recomputing them in the background. */
  stale: boolean;
  datasets: Record<string, ScoreBreakdown>;
  papers: Record<string, ScoreBreakdown>;
}

export interface SimilarPair {
  a: { id: number; title: string; owner: string | null };
  b: { id: number; title: string; owner: string | null };
  similarity: number;
  shared_terms: string[];
}

export interface ChecklistPrior {
  label: "likely_met" | "unclear" | "likely_missing";
  signal: number;
  similarity: number;
  coverage: number;
  best_marker: string | null;
  /** The configured ML_PRIOR_SIGNAL variant and its weights (absent on reviews stored before they were recorded). */
  variant?: "coverage" | "similarity" | "combined";
  weights?: { similarity: number; coverage: number };
  met_at?: number;
  missing_below?: number;
}

type MetricRow = { "ndcg@5": number; "recall@5": number; "precision@5": number };
type RecallRow = { "r@1": number; "r@3": number };
type ClassifierRow = { accuracy: number; macro_f1: number };
type ClosenessRange = { min: number; mean: number; max: number };
type LlmCondition = { skipped?: boolean; message?: string; llm_vs_gold?: ClassifierRow; llm_vs_prior_agreement?: number };

export interface MlParameter {
  name: string;
  env: string;
  value: string | number | null;
  default: string | number | null;
  description: string;
}

export interface EvalResults {
  available: boolean;
  /** The values the running API uses right now (backend/app/config.py, overridable by env vars). */
  parameters?: MlParameter[];
  message?: string;
  generated_at?: string;
  model?: string;
  commit?: string;
  reranker?: {
    task: string;
    ideas: number;
    candidates: number;
    label_counts: Record<string, number>;
    default_weights: { semantic: number; bm25: number; prior: number };
    summary: Record<string, MetricRow>;
    weight_selection_cv: { "ndcg@5": number; note: string };
    apriori_weights: { weights: { semantic: number; bm25: number; prior: number }; "ndcg@5": number };
    weight_sweep: { note: string; default_rank: number; grid_points: number };
  };
  evidence?: EvidenceResults;
  prior?: {
    task: string;
    labels: Record<string, number>;
    majority_baseline: ClassifierRow & { label: string };
    leave_one_submission_out: Record<string, ClassifierRow>;
    variant_selection_nested_cv: ClassifierRow & { note: string };
    fitted_on_all: { variant: string; prior_met_at: number; prior_missing_below: number; in_sample_accuracy: number };
    configured: { variant: string; prior_met_at: number; prior_missing_below: number };
  };
  novelty?: {
    ideas: number;
    papers: { near_duplicate: number; same_field_different: number };
    near_duplicate_closeness: ClosenessRange;
    same_field_different_closeness: ClosenessRange;
    auc_idea_level: number;
    auc_paper_level_mean: number;
    loo_cut_accuracy: number;
    thresholds: { low_at: number; high_below: number };
  };
  similar_projects?: { pairs: number; duplicates: number; auc: number; precision: number | null; recall: number; threshold: number };
  llm_reviewer?: {
    skipped: boolean;
    message?: string;
    prior_hidden?: LlmCondition;
    prior_shown?: LlmCondition;
  };
}

const p = (id: number | string) => `/projects/${id}`;

export interface EvidenceConfig {
  production: boolean;
  chunk_words: number;
  mean_chunks_per_submission: number;
  queries: number;
  chance: RecallRow;
  bm25: RecallRow;
  embeddings: RecallRow;
  hybrid: RecallRow;
}

export interface EvidenceResults {
  task: string;
  note: string;
  chunk_sizes: string[];
  [config: string]: string | string[] | number | EvidenceConfig;
}

export const mlApi = {
  insights: (id: number | string) => request<ProjectInsights>("GET", `${p(id)}/insights`),
  scores: (id: number | string) => request<MlScores>("GET", `${p(id)}/ml/scores`),
  similarProjects: () =>
    request<{ model: string; threshold: number; pairs: SimilarPair[]; compared: number; pending: number }>("GET", "/faculty/similar-projects"),
  evals: () => request<EvalResults>("GET", "/evals/latest"),
};

export const mlKeys = {
  insights: (id: number | string) => ["project", String(id), "ml", "insights"] as const,
  scores: (id: number | string) => ["project", String(id), "ml", "scores"] as const,
  similar: ["faculty", "similar-projects"] as const,
  evals: ["evals", "latest"] as const,
};

export const useInsights = (id: number | string, enabled = true) =>
  useQuery({ queryKey: mlKeys.insights(id), queryFn: () => mlApi.insights(id), retry: false, staleTime: 30_000, enabled });
export const useMlScores = (id: number | string) =>
  useQuery({ queryKey: mlKeys.scores(id), queryFn: () => mlApi.scores(id), retry: false, staleTime: 30_000 });
export const useSimilarProjects = () =>
  useQuery({ queryKey: mlKeys.similar, queryFn: mlApi.similarProjects, retry: false, staleTime: 60_000 });
export const useEvals = () => useQuery({ queryKey: mlKeys.evals, queryFn: mlApi.evals, staleTime: 300_000 });

export const pct = (x: number | null | undefined, digits = 0) => (x == null ? "-" : `${(x * 100).toFixed(digits)}%`);

/** True once the element has been scrolled into view (then stays true). Used to load below-the-fold ML cards. */
export function useSeen<T extends Element>(): [React.RefObject<T | null>, boolean] {
  const ref = React.useRef<T>(null);
  const [seen, setSeen] = React.useState(false);
  React.useEffect(() => {
    const el = ref.current;
    if (seen || !el) return;
    if (typeof IntersectionObserver === "undefined") {
      setSeen(true);
      return;
    }
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) setSeen(true);
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, [seen]);
  return [ref, seen];
}
