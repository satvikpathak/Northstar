/** Build-time frontend config: API origin, mock mode, demo accounts, and the agent model and effort lists. */

/**
 * Backend origin; the REST API lives under `${API_URL}/api`.
 * Production builds default to "" (same origin: the Cloudflare Worker sends /api/* to the API service, so there is
 * no CORS and no second origin in the CSP). `next dev` defaults to the local API on port 8000. An explicit
 * NEXT_PUBLIC_API_URL (inlined at build time) always wins.
 */
export const API_URL = resolveApiUrl(process.env.NEXT_PUBLIC_API_URL, process.env.NODE_ENV);

export function resolveApiUrl(configured: string | undefined, nodeEnv: string | undefined): string {
  const value = configured?.trim() || (nodeEnv === "production" ? "" : "http://localhost:8000");
  return value.replace(/\/+$/, "");
}
export const API_BASE = `${API_URL}/api`;

/** Dev-only fixture mode. Off unless NEXT_PUBLIC_MOCK=1 at build time. */
export const MOCK = process.env.NEXT_PUBLIC_MOCK === "1";

// Must match backend app/agents/pricing.py ALLOWED_MODELS (the keys of PRICES).
export const MODELS = ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"] as const;
// Must match backend app/agents/seed.py EFFORTS.
export const EFFORTS = ["low", "medium", "high", "xhigh", "max"] as const;

export const DEMO_ACCOUNTS = [
  { email: "student@demo.edu", role: "student" },
  { email: "faculty@demo.edu", role: "faculty" },
  { email: "admin@demo.edu", role: "admin" },
] as const;
export const DEMO_PASSWORD = "demo1234";
