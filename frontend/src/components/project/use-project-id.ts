"use client";

/** Hook that reads the [id] route parameter on project pages. */

import { useParams } from "next/navigation";

export function useProjectId(): string {
  const params = useParams<{ id: string }>();
  return String(params.id);
}
