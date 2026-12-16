/**
 * Origin lock for the web service (src/middleware.ts runs it first, on every request).
 *
 * In production the only way in is the Cloudflare Worker (edge/), which adds `x-pp-edge-secret: <EDGE_SECRET>` to
 * every request it forwards. The Cloud Run URL (*.run.app) is public, so without this check anyone could skip
 * Cloudflare (its WAF, rate limits and cache) and hit the origin directly.
 *
 * - Secret present and equal (constant-time compare): pass.
 * - Missing or wrong: 308 to PUBLIC_URL for a GET/HEAD on another host (a visitor who found the run.app URL lands on
 *   the real site), otherwise 403. Never a redirect on the public host itself (no loop) and never for writes.
 * - DEPLOY_ENV=production with no secret, or one shorter than 32 characters: 503 for everything (fail closed).
 * - No secret outside production (local development): open.
 * Nothing is exempt: the web service has no health route (Cloud Run's startup probe is TCP, and the Docker
 * HEALTHCHECK sends the secret).
 */

export const EDGE_HEADER = "x-pp-edge-secret";
export const MIN_SECRET_LENGTH = 32;

export type GateEnv = Record<string, string | undefined>;
export type GateInput = {
  method: string;
  host: string | null;
  pathname: string;
  search: string;
  provided: string | null;
  env: GateEnv;
};
export type GateResult =
  | { pass: true }
  | { pass: false; status: 403 | 503 }
  | { pass: false; status: 308; location: string };

/** Constant-time compare of two strings (no early exit on the first differing character or on length). */
export function sameSecret(a: string, b: string): boolean {
  let diff = a.length ^ b.length;
  const n = Math.max(a.length, b.length);
  for (let i = 0; i < n; i++) diff |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
  return diff === 0;
}

function publicOrigin(value: string | undefined): URL | null {
  if (!value) return null;
  try {
    const u = new URL(value.trim());
    return u.protocol === "https:" && !u.username && !u.password ? u : null;
  } catch {
    return null;
  }
}

export function edgeGate({ method, host, pathname, search, provided, env }: GateInput): GateResult {
  const secret = env.EDGE_SECRET?.trim() ?? "";
  const production = env.DEPLOY_ENV?.trim().toLowerCase() === "production";
  if (production && secret.length < MIN_SECRET_LENGTH) return { pass: false, status: 503 };
  if (!secret) return { pass: true };
  if (provided !== null && sameSecret(provided, secret)) return { pass: true };

  const target = publicOrigin(env.PUBLIC_URL);
  const read = method === "GET" || method === "HEAD";
  if (target && read && (host ?? "").toLowerCase() !== target.host.toLowerCase()) {
    // String concatenation on a fixed origin, never URL resolution: "//evil.example" stays a path on our host.
    const path = "/" + pathname.replace(/^[/\\]+/, "");
    return { pass: false, status: 308, location: `${target.origin}${path}${search}` };
  }
  return { pass: false, status: 403 };
}
