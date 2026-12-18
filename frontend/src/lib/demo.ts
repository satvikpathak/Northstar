"use client";

/** Demo hooks: whether the API offers the public read-only demo, or runs the scripted test model. */

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";

/** True only when the API offers the public read-only demo (PUBLIC_DEMO on). */
export function useDemoMode(): boolean {
  const q = useQuery({ queryKey: ["health"], queryFn: api.health, staleTime: 5 * 60_000, retry: false });
  return q.data?.demo === true;
}

/** Demo mode plus whether the API has answered yet, for UI that must not change label after it appears. */
export function useDemoStatus(): { on: boolean; known: boolean } {
  const q = useQuery({ queryKey: ["health"], queryFn: api.health, staleTime: 5 * 60_000, retry: false });
  return { on: q.data?.demo === true, known: q.isSuccess || q.isError };
}

/** True when the API answers with the scripted test model instead of Claude (never in production). Shares the
 *  health request above. */
export function useSimulatedModel(): boolean {
  const q = useQuery({ queryKey: ["health"], queryFn: api.health, staleTime: 5 * 60_000, retry: false });
  return q.data?.llm_fake === true;
}
