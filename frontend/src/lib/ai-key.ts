"use client";

/** Your own model API key (bring your own key): status, the provider catalogue and the hooks that read them. */

import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import type { AiKeyStatus, AiProvider } from "./types";

export const aiKeyQk = ["account", "ai-key"] as const;
export const aiProvidersQk = ["account", "ai-providers"] as const;
/** Set when the user skips the optional key step, so sign-in stops offering it. */
/** True when the agents run live on the user's saved key; a key the server cannot decrypt does not count. */
export function keyUsable(status: AiKeyStatus | undefined | null): boolean {
  return Boolean(status?.key?.usable);
}

/** The extra buttons beside "Check and save key": Cancel goes back to a usable saved key (so it is shown only
 * while replacing one); Delete removes a saved key the server can no longer read. */
export function keyFormActions(status: AiKeyStatus | undefined | null, replacing: boolean): { cancel: boolean; remove: boolean } {
  const saved = status?.key;
  return { cancel: Boolean(saved?.usable && replacing), remove: Boolean(saved && !saved.usable) };
}

export const WELCOME_SKIPPED = "northstar.welcome.skipped";

/** Whether the signed-in user saved a key (provider, model, last 4 characters; never the key). */
export function useAiKey(enabled = true) {
  return useQuery<AiKeyStatus>({ queryKey: aiKeyQk, queryFn: api.account.aiKey, staleTime: 60_000, enabled });
}

export function useAiProviders() {
  return useQuery<AiProvider[]>({ queryKey: aiProvidersQk, queryFn: api.account.aiProviders, staleTime: Infinity });
}

/** "$1.00 in / $5.00 out per 1M tokens". */
export function priceText(input: number, output: number): string {
  const f = (n: number) => `$${n.toFixed(2)}`;
  return `${f(input)} in / ${f(output)} out per 1M tokens`;
}
