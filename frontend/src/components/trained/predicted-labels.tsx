"use client";

/** Labels a trained model predicts for the project text (useTrainedPrediction); hidden if unavailable. */

import { Brain } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useTrainedPrediction, type TrainedModelName } from "@/lib/trained";

const COPY: Record<TrainedModelName, { title: string; note: string }> = {
  research_area: {
    title: "Research area",
    note: "Predicted by ProjectPilot's own neural network, trained on 1.1 million arXiv papers (arXiv categories).",
  },
  task_types: {
    title: "Dataset task types this project needs",
    note: "Predicted by ProjectPilot's own neural network, trained on 108,000 Hugging Face dataset cards. The Dataset Scout uses these to search and rank.",
  },
};

/**
 * Top predictions of one trained model for the project text. Renders nothing when the model is not
 * available on the server, so the page works the same without the weights.
 */
export function PredictedLabels({ model, text }: { model: TrainedModelName; text: string }) {
  const { available, data, isLoading, isError } = useTrainedPrediction(model, text);
  if (!available || isError || text.trim().length < 3) return null;
  const copy = COPY[model];
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="flex items-center gap-2 text-sm">
          <Brain className="size-4 text-primary" /> {copy.title}
        </CardTitle>
      </CardHeader>
      <CardContent className="grid gap-2">
        {isLoading || !data ? (
          <Skeleton className="h-6 w-2/3" />
        ) : (
          <ul className="flex flex-wrap gap-1.5" aria-label={copy.title}>
            {data.labels.map((l) => (
              <li key={l.code}>
                <Badge variant={l.above_threshold ? "default" : "outline"} title={`${l.code}: ${l.name}`}>
                  {model === "research_area" ? `${l.code} · ${l.name}` : l.name}
                  <span className="tabular-nums opacity-70">{Math.round(l.probability * 100)}%</span>
                </Badge>
              </li>
            ))}
          </ul>
        )}
        <p className="text-xs text-muted-foreground">
          {copy.note} Highlighted labels pass the model&apos;s decision threshold; percentages are calibrated probabilities.
        </p>
      </CardContent>
    </Card>
  );
}
