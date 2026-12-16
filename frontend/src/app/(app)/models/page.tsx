/** Old /models route: redirects to the trained models section of /evals. */

import { redirect } from "next/navigation";

// The trained models now live on the ML evaluation page, next to the other evaluations.
export default function TrainedModelsPage() {
  redirect("/evals#models");
}
