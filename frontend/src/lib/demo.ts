"use client";

/** Demo hooks: whether the API has seeded demo accounts, or runs the scripted test model. */

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { DEMO_ACCOUNTS, DEMO_PASSWORD } from "@/lib/config";

/** True only when the API reports seeded demo accounts (SEED_DEMO on, not production). */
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

/** Credentials of a seeded demo account. Used to sign in, never rendered. */
export function demoCredentials(role: (typeof DEMO_ACCOUNTS)[number]["role"] = "student") {
  const account = DEMO_ACCOUNTS.find((a) => a.role === role) ?? DEMO_ACCOUNTS[0];
  return { email: account.email, password: DEMO_PASSWORD };
}
