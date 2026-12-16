import { Suspense } from "react";
import { PlanView } from "./plan-view";

export default function PlanPage() {
  return (
    <Suspense>
      <PlanView />
    </Suspense>
  );
}
