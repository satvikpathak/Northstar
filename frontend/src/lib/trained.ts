"use client";

/** Client and hooks for the two trained neural networks: model status, curves and predictions. */

import { useQuery } from "@tanstack/react-query";
import { request } from "./api";
import { TRAINED_MAX_CHARS, TRAINED_TOP_K } from "./limits";

/** The two neural networks ProjectPilot trained itself (see training/ and notebooks/ in the repository). */
export type TrainedModelName = "research_area" | "task_types";

export interface TrainedLabel {
  code: string;
  name: string;
  probability: number;
  above_threshold: boolean;
}

export interface TrainedPrediction {
  model: TrainedModelName;
  labels: TrainedLabel[];
  threshold: number;
  run: string | null;
}

export interface CurvePoint {
  epoch: number;
  train_loss: number;
  val_loss: number;
  val_micro_f1: number;
  val_macro_f1: number;
  val_precision_at_1: number;
}

export interface ComparisonRow {
  model: string;
  micro_f1: number;
  macro_f1: number;
  precision_at_1: number;
  precision_at_3: number;
  primary_top1_accuracy: number | null;
  primary_top3_accuracy: number | null;
}

export interface LabelScore {
  label: string;
  precision: number;
  recall: number;
  f1: number;
  support: number;
}

export interface TrainedSummary {
  title: string;
  run_dir: string;
  model_card: string;
  notebook: string;
  data_source: string;
  data_licence: string;
  rows: { train: number; val: number; test: number };
  num_labels: number;
  architecture: {
    encoder: string;
    hidden_sizes: number[];
    dropout: number;
    num_parameters: number;
    loss: string;
    optimiser: string;
    word_features?: number | null;
  };
  hardware: string;
  train_wall_seconds: number;
  best_epoch: number;
  curves: CurvePoint[];
  test: Record<string, number | null>;
  comparison: ComparisonRow[];
  best_labels: LabelScore[];
  worst_labels: LabelScore[];
}

export interface TrainedModelInfo {
  name: TrainedModelName;
  available: boolean;
  problem: string | null;
  summary: TrainedSummary | null;
}

const PATHS: Record<TrainedModelName, string> = {
  research_area: "/ml/research-area",
  task_types: "/ml/task-types",
};

export const trainedApi = {
  status: () => request<{ models: TrainedModelInfo[] }>("GET", "/ml/trained-models"),
  predict: (model: TrainedModelName, text: string, topK = TRAINED_TOP_K) =>
    request<TrainedPrediction>("POST", PATHS[model], { body: { text, top_k: topK } }),
};

export const useTrainedModels = () =>
  useQuery({ queryKey: ["trained-models"], queryFn: trainedApi.status, staleTime: 5 * 60_000, retry: false });

/** Prediction for a text; disabled (and the UI hidden) when the model is not loaded on the server. */
export function useTrainedPrediction(model: TrainedModelName, text: string) {
  const status = useTrainedModels();
  const available = status.data?.models.find((m) => m.name === model)?.available ?? false;
  const query = useQuery({
    queryKey: ["trained-prediction", model, text],
    queryFn: () => trainedApi.predict(model, text.slice(0, TRAINED_MAX_CHARS)),
    enabled: available && text.trim().length >= 3,
    staleTime: Infinity,
    retry: false,
  });
  return { available, ...query };
}
