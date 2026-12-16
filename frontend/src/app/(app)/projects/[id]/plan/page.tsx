/** Plan tab route: wraps PlanView in Suspense because it reads the URL search params. */

import { Suspense } from "react";
import { PlanView } from "./plan-view";

export default function PlanPage() {
  return (
    <Suspense>
      <PlanView />
    </Suspense>
  );
}
