"use client";

import { PageHeader } from "@/components/states";
import { ModelsSection } from "@/components/trained/models-section";

export default function TrainedModelsPage() {
  return (
    <div className="mx-auto grid w-full max-w-6xl gap-6 p-4 sm:p-6">
      <PageHeader
        title="Models we trained"
        description="The research-area classifier and the dataset task-type predictor behind ProjectPilot's suggestions."
      />
      <ModelsSection />
    </div>
  );
}
