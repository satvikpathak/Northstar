import { Suspense } from "react";
import { ScopeView } from "./scope-view";

export default function ScopePage() {
  return (
    <Suspense>
      <ScopeView />
    </Suspense>
  );
}
