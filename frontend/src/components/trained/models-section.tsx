"use client";

/** Models we trained section of /evals: training curves and test metrics (useTrainedModels). */

import { Brain } from "lucide-react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { EmptyState } from "@/components/states";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useTrainedModels, type TrainedSummary } from "@/lib/trained";

const fmt = (v: number | null | undefined, digits = 3) => (v == null ? "-" : v.toFixed(digits));
const tooltipStyle = {
  background: "var(--popover)",
  border: "1px solid var(--border)",
  borderRadius: 8,
  fontSize: 12,
  color: "var(--popover-foreground)",
};

function Curves({ s }: { s: TrainedSummary }) {
  const axis = { tick: { fill: "var(--muted-foreground)", fontSize: 11 }, tickLine: false, axisLine: false };
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <figure className="h-56" aria-label={`${s.title}: training and validation loss per epoch`}>
        <figcaption className="mb-1 text-xs text-muted-foreground">Loss per epoch</figcaption>
        <ResponsiveContainer width="100%" height="90%">
          <LineChart data={s.curves} margin={{ top: 4, right: 8, bottom: 0, left: -12 }}>
            <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" />
            <XAxis dataKey="epoch" {...axis} />
            <YAxis {...axis} domain={["auto", "auto"]} />
            <Tooltip contentStyle={tooltipStyle} />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            <Line dataKey="train_loss" name="train" stroke="var(--chart-1, #2563eb)" dot={false} strokeWidth={2} />
            <Line dataKey="val_loss" name="validation" stroke="var(--chart-2, #f97316)" dot={false} strokeWidth={2} />
          </LineChart>
        </ResponsiveContainer>
      </figure>
      <figure className="h-56" aria-label={`${s.title}: validation F1 per epoch`}>
        <figcaption className="mb-1 text-xs text-muted-foreground">Validation scores per epoch (best epoch {s.best_epoch})</figcaption>
        <ResponsiveContainer width="100%" height="90%">
          <LineChart data={s.curves} margin={{ top: 4, right: 8, bottom: 0, left: -12 }}>
            <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" />
            <XAxis dataKey="epoch" {...axis} />
            <YAxis {...axis} domain={[0, 1]} />
            <Tooltip contentStyle={tooltipStyle} formatter={(v) => Number(v).toFixed(3)} />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            <Line dataKey="val_micro_f1" name="micro-F1" stroke="var(--chart-1, #2563eb)" dot={false} strokeWidth={2} />
            <Line dataKey="val_macro_f1" name="macro-F1" stroke="var(--chart-2, #f97316)" dot={false} strokeWidth={2} />
            <Line dataKey="val_precision_at_1" name="precision@1" stroke="var(--chart-3, #64748b)" dot={false} strokeWidth={2} />
          </LineChart>
        </ResponsiveContainer>
      </figure>
    </div>
  );
}

function ModelCard({ s }: { s: TrainedSummary }) {
  const hasPrimary = s.comparison.some((r) => r.primary_top1_accuracy != null);
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Brain className="size-4 text-primary" /> {s.title}
        </CardTitle>
        <p className="text-xs text-muted-foreground">
          {s.rows.train.toLocaleString()} training / {s.rows.val.toLocaleString()} validation / {s.rows.test.toLocaleString()} test
          examples, {s.num_labels} labels. Data: {s.data_source} ({s.data_licence.split(" (")[0]}).{" "}
          {s.architecture.word_features ? "Wide & deep network: MLP" : "MLP head"}{" "}
          {[384, ...s.architecture.hidden_sizes, s.num_labels].join(" → ")} on {s.architecture.encoder} embeddings
          {s.architecture.word_features
            ? ` plus a linear layer on ${s.architecture.word_features.toLocaleString()} TF-IDF word features, trained together`
            : ""}
          ,{" "}
          {s.architecture.num_parameters.toLocaleString()} parameters, trained in {(s.train_wall_seconds / 60).toFixed(1)} min on CPU (
          {s.hardware}).
        </p>
      </CardHeader>
      <CardContent className="grid gap-6">
        <Curves s={s} />
        <div className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Model (held-out test set)</TableHead>
                <TableHead className="text-right">micro-F1</TableHead>
                <TableHead className="text-right">macro-F1</TableHead>
                <TableHead className="text-right">precision@1</TableHead>
                {hasPrimary && <TableHead className="text-right">primary in top-3</TableHead>}
              </TableRow>
            </TableHeader>
            <TableBody>
              {s.comparison.map((r, i) => (
                <TableRow key={r.model} className={i === 0 ? "font-medium" : undefined}>
                  <TableCell>{r.model}</TableCell>
                  <TableCell className="text-right tabular-nums">{fmt(r.micro_f1)}</TableCell>
                  <TableCell className="text-right tabular-nums">{fmt(r.macro_f1)}</TableCell>
                  <TableCell className="text-right tabular-nums">{fmt(r.precision_at_1)}</TableCell>
                  {hasPrimary && <TableCell className="text-right tabular-nums">{fmt(r.primary_top3_accuracy)}</TableCell>}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
        <div className="grid gap-4 text-xs md:grid-cols-2">
          {(["best_labels", "worst_labels"] as const).map((key) => (
            <div key={key}>
              <p className="mb-1 font-medium">{key === "best_labels" ? "Best labels (test F1)" : "Hardest labels (test F1)"}</p>
              <ul className="grid gap-0.5 text-muted-foreground">
                {s[key].map((l) => (
                  <li key={l.label} className="flex justify-between gap-2">
                    <span className="truncate">{l.label}</span>
                    <span className="tabular-nums">
                      {fmt(l.f1)} <span className="opacity-60">(n={l.support})</span>
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
        {/* break-all: the run-file paths have no spaces and would push a phone screen sideways */}
        <p className="text-xs text-muted-foreground">
          Calibration error (ECE) {fmt(s.test.ece_raw, 4)} raw, {fmt(s.test.ece_temperature_scaled, 4)} after temperature scaling.
          Every number here is read from the committed run files: <code className="break-all">{s.run_dir}</code>; model
          card <code className="break-all">{s.model_card}</code>
          {s.notebook ? (
            <>
              ; notebook <code className="break-all">{s.notebook}</code>
            </>
          ) : null}
          .
        </p>
      </CardContent>
    </Card>
  );
}

/** "Models we trained": curves and test metrics of ProjectPilot's own neural networks. */
export function ModelsSection() {
  const { data, isLoading, isError } = useTrainedModels();
  const models = (data?.models ?? []).filter((m) => m.summary);
  return (
    <section aria-labelledby="trained-models-heading" className="grid gap-4">
      <div>
        <h2 id="trained-models-heading" className="text-base font-semibold tracking-tight">
          Models we trained
        </h2>
        <p className="mt-0.5 text-xs text-muted-foreground">
          Neural networks trained by the ProjectPilot team on public data, with their real training curves and held-out test results.
        </p>
      </div>
      {isLoading ? (
        <Skeleton className="h-96 rounded-xl" />
      ) : isError || models.length === 0 ? (
        <EmptyState icon={Brain} title="Trained models are not loaded" description="This server has no trained model weights, so this section is empty." className="py-8" />
      ) : (
        models.map((m) => <ModelCard key={m.name} s={m.summary as TrainedSummary} />)
      )}
    </section>
  );
}
