"use client";

/** Hooks for the public landing data: stats and agents (no login needed). */

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";

/** Landing numbers from GET /api/public/stats. Never replaced by typed values: the UI shows a placeholder instead. */
export function usePublicStats() {
  return useQuery({ queryKey: ["public", "stats"], queryFn: api.publicStats, staleTime: 5 * 60_000, retry: 1 });
}

/** Agents and their recent examples from GET /api/public/agents. */
export function usePublicAgents() {
  return useQuery({ queryKey: ["public", "agents"], queryFn: api.publicAgents, staleTime: 5 * 60_000, retry: 1 });
}
