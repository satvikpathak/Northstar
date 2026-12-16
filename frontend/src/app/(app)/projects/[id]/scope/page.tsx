/** Scope tab route: wraps ScopeView in Suspense because it reads the URL search params. */

import { Suspense } from "react";
import { ScopeView } from "./scope-view";

export default function ScopePage() {
  return (
    <Suspense>
      <ScopeView />
    </Suspense>
  );
}
