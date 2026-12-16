import { redirect } from "next/navigation";

// The trained models now live on the ML evaluation page, next to the other evaluations.
export default function TrainedModelsPage() {
  redirect("/evals#models");
}
