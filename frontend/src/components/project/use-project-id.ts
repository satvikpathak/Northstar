"use client";

import { useParams } from "next/navigation";

export function useProjectId(): string {
  const params = useParams<{ id: string }>();
  return String(params.id);
}
