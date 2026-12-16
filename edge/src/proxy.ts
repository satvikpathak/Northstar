/**
 * ProjectPilot edge proxy (Cloudflare Worker).
 *
 * Every request for the public site passes through here before it reaches Google Cloud Run:
 *   /api and /api/*  -> API_ORIGIN (the FastAPI service)
 *   everything else  -> WEB_ORIGIN (the Next.js service)
 * Build assets (/_next/static/*, public files) never get here: Workers Static Assets serves them first (wrangler.toml).
 *
 * Why a Worker and not a plain DNS record:
 * - Both Cloud Run URLs are public. The Worker adds a secret header (x-pp-edge-secret) that both apps require, so a
 *   request that skips Cloudflare is refused at the origin (no CDN bypass).
 * - One public origin for the browser: the web pages call /api on the same host, so production needs no CORS.
 * - Security headers, scanner blocking and the cache policy live in one small, tested file.
 */

export interface RateLimiter {
  limit(options: { key: string }): Promise<{ success: boolean }>;
}

export interface Env {
  API_ORIGIN?: string;
  WEB_ORIGIN?: string;
  EDGE_SECRET?: string;
  /** Optional Workers rate-limit binding (wrangler.toml); only login/register POSTs consult it. */
  RATE_LIMITER?: RateLimiter;
}

/** Paths only vulnerability scanners ask for. They get a bare 404 here and never cost an origin request. */
export const SCANNER_PATHS: RegExp[] = [
  /\/\.(?:env|git|aws|ssh|svn|hg|DS_Store|htaccess|htpasswd|npmrc|docker)/i, // dotfiles with secrets, at any depth
  /^\/(?:wp-admin|wp-includes|wp-content|wordpress)(?:\/|$)/i, // WordPress
  /^\/(?:wp-login|xmlrpc)\.php$/i,
  /^\/(?:phpmyadmin|pma|adminer)(?:\/|$)/i, // database admin tools
  /\.(?:php\d?|asp|aspx|jsp|cgi)$/i, // server-side scripts this app never has
  /^\/cgi-bin(?:\/|$)/i,
  /^\/(?:server-status|server-info)$/i, // Apache status pages
  /^\/actuator(?:\/|$)/i, // Spring Boot
  /^\/vendor\/phpunit(?:\/|$)/i,
  /^\/(?:config|credentials|secrets)\.(?:json|ya?ml)$/i,
];

export function isScannerPath(path: string): boolean {
  return SCANNER_PATHS.some((re) => re.test(path));
}

/**
 * The CACHEABLE allowlist: content-hashed build assets, fonts and images. Only these may be stored by Cloudflare, and
 * even then the origin's Cache-Control decides (a `private` or `no-store` answer is never stored).
 * Pages and /api are never cached: they are per-user.
 */
const CACHEABLE_PATH = /^\/_next\/static\/|\.(?:woff2?|png|jpe?g|webp|svg|ico|gif|avif)$/i;

export function isCacheable(method: string, path: string): boolean {
  return (method === "GET" || method === "HEAD") && !isApiPath(path) && CACHEABLE_PATH.test(path);
}

function isApiPath(path: string): boolean {
  return path === "/api" || path.startsWith("/api/");
}

const ALLOWED_METHODS = new Set(["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]);
const MAX_BODY_BYTES = 25 * 1024 * 1024; // above the API's 20 MB upload limit, so the API gives the friendly error
const MIN_SECRET_LENGTH = 32;

/** CSP for anything that is not an HTML page (JSON, SSE, files): nothing may load, frame or submit from it. */
export const API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'";
/** Only for HTML that arrives without the Next middleware's nonce CSP: blocks framing, never blocks scripts. */
const FALLBACK_HTML_CSP = "frame-ancestors 'none'; base-uri 'none'; object-src 'none'";

const SECURITY_HEADERS: Record<string, string> = {
  "Strict-Transport-Security": "max-age=63072000; includeSubDomains; preload",
  "X-Frame-Options": "DENY",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "Permissions-Policy":
    "camera=(), microphone=(), geolocation=(), payment=(), usb=(), serial=(), hid=(), midi=(), bluetooth=(), " +
    "display-capture=(), browsing-topics=(), accelerometer=(), gyroscope=(), magnetometer=(), xr-spatial-tracking=(), idle-detection=()",
  "Cross-Origin-Opener-Policy": "same-origin",
};

/** Headers that only tell an attacker what runs behind us. */
const BANNER_HEADERS = ["server", "x-powered-by", "via", "x-cloud-trace-context", "alt-svc"];

/** An origin must be https (http only to this machine, for `wrangler dev`) and not the wrangler.toml placeholder. */
function parseOrigin(value: string | undefined): URL | null {
  if (!value || /REPLACE/i.test(value)) return null;
  try {
    const url = new URL(value);
    const loopback = url.hostname === "127.0.0.1" || url.hostname === "localhost";
    if (url.protocol === "https:" || (url.protocol === "http:" && loopback)) return url;
  } catch {
    // not a URL
  }
  return null;
}

function json(status: number, body: Record<string, unknown>, extra: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store", ...extra },
  });
}

/** Adds the security headers to a response of ours or the origin's. The body stream is passed on untouched. */
function secure(res: Response, path: string, requestId: string): Response {
  const out = new Response(res.body, res); // same status, headers and stream; headers become mutable
  const h = out.headers;
  for (const name of BANNER_HEADERS) h.delete(name);
  for (const name of [...h.keys()]) if (name.startsWith("x-envoy-")) h.delete(name);
  for (const [name, value] of Object.entries(SECURITY_HEADERS)) h.set(name, value);
  if (!h.has("content-security-policy")) {
    const html = (h.get("content-type") ?? "").includes("text/html");
    h.set("Content-Security-Policy", html ? FALLBACK_HTML_CSP : API_CSP);
  }
  if (isApiPath(path)) h.set("Cross-Origin-Resource-Policy", "same-origin");
  h.set("x-request-id", requestId);
  return out;
}

/** Strips URLs from an error message so a log line never names an origin. */
function scrub(err: unknown): string {
  return String(err).slice(0, 200).replace(/https?:\/\/\S+/g, "<origin>");
}

export async function handle(request: Request, env: Env, upstream: typeof fetch = fetch): Promise<Response> {
  const requestId = crypto.randomUUID();
  const url = new URL(request.url);
  const path = url.pathname;
  const done = (res: Response) => secure(res, path, requestId);

  if (url.protocol === "http:") {
    url.protocol = "https:";
    return done(new Response(null, { status: 301, headers: { location: url.toString() } }));
  }
  if (isScannerPath(path)) return done(new Response(null, { status: 404, headers: { "cache-control": "no-store" } }));
  if (!ALLOWED_METHODS.has(request.method)) return done(json(405, { detail: "Method not allowed" }));
  if (Number(request.headers.get("content-length") ?? 0) > MAX_BODY_BYTES) {
    return done(json(413, { detail: "Request body too large" }));
  }

  // Fail closed: a missing or placeholder setting must never send traffic somewhere unexpected or unprotected.
  const api = parseOrigin(env.API_ORIGIN);
  const web = parseOrigin(env.WEB_ORIGIN);
  const secret = env.EDGE_SECRET ?? "";
  if (!api || !web || secret.length < MIN_SECRET_LENGTH) {
    return done(json(503, { detail: "Edge is not configured", request_id: requestId }));
  }

  const clientIp = request.headers.get("cf-connecting-ip");
  if (env.RATE_LIMITER && request.method === "POST" && path.startsWith("/api/auth/")) {
    const { success } = await env.RATE_LIMITER.limit({ key: clientIp ?? "unknown" });
    if (!success) return done(json(429, { detail: "Too many attempts, try again shortly" }, { "retry-after": "10" }));
  }

  const origin = isApiPath(path) ? api : web;
  const target = new URL(path + url.search, origin);
  const headers = new Headers(request.headers);
  headers.delete("host");
  headers.set("x-pp-edge-secret", secret);
  // The apps read the visitor IP (for rate limits) from this header only when the edge secret is right.
  if (clientIp) headers.set("x-pp-client-ip", clientIp);
  else headers.delete("x-pp-client-ip");
  headers.set("x-request-id", requestId);
  headers.set("x-forwarded-host", url.host);
  headers.set("x-forwarded-proto", "https");

  const hasBody = request.method !== "GET" && request.method !== "HEAD";
  const init: RequestInit = {
    method: request.method,
    headers,
    body: hasBody ? request.body : undefined,
    redirect: "manual",
    // cacheEverything without a TTL: Cloudflare stores the asset only as long as the origin's Cache-Control allows.
    // Everything else uses cache: "no-store", NOT cf.cacheTtl: 0, which makes pages cache-eligible and lets the
    // zone's browser TTL replace the origin's no-store (a Crimefloor bug).
    ...(isCacheable(request.method, path) ? { cf: { cacheEverything: true } } : { cache: "no-store" as const }),
  };

  const started = Date.now();
  let res: Response;
  try {
    res = await upstream(target.toString(), init);
  } catch (err) {
    console.error(JSON.stringify({ msg: "origin fetch failed", request_id: requestId, path, error: scrub(err) }));
    return done(json(502, { detail: "Upstream unavailable", request_id: requestId }));
  }
  // No IP, user or query string in the log line: the request id is enough to find the origin's own log.
  console.log(JSON.stringify({ request_id: requestId, method: request.method, path, status: res.status, ms: Date.now() - started }));

  const location = res.headers.get("location");
  if (location) {
    try {
      const loc = new URL(location, target);
      if (loc.host === api.host || loc.host === web.host) {
        loc.protocol = "https:";
        loc.host = url.host;
        res = new Response(res.body, res);
        res.headers.set("location", loc.toString());
      }
    } catch {
      // not a URL: pass it on as sent
    }
  }
  return done(res);
}
