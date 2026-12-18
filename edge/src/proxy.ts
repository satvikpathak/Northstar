/**
 * Northstar edge proxy (Cloudflare Worker "northstar-edge").
 *
 * Every request for the public site passes through here:
 *   /api and /api/*  -> API_ORIGIN (the FastAPI service on Render, https://northstar-api.onrender.com)
 *   everything else  -> the WEB service binding (the Next.js Worker "northstar-web", which has no public URL);
 *                       WEB_ORIGIN (a URL) instead, for local testing only
 * Build assets (/_next/static/*, public files) never get here: Workers Static Assets serves them first (wrangler.toml).
 * Cron Triggers (handleScheduled) keep the free Render service awake and can run the weekly check-in.
 *
 * Why a Worker and not a plain DNS record:
 * - The onrender.com URL is public. The Worker adds a secret header (x-pp-edge-secret) that the API (and the web
 *   Worker) require, so a request that skips Cloudflare is refused (no CDN bypass).
 * - One public origin for the browser: the web pages call /api on the same host, so production needs no CORS.
 * - Security headers, scanner blocking and the cache policy live in one small, tested file.
 */

export interface RateLimiter {
  limit(options: { key: string }): Promise<{ success: boolean }>;
}

export interface Env {
  API_ORIGIN?: string;
  /** Service binding to the northstar-web Worker (wrangler.toml [[services]]). */
  WEB?: Fetcher;
  /** Only when there is no WEB binding: a URL of the web app (wrangler dev against a local Next server). */
  WEB_ORIGIN?: string;
  EDGE_SECRET?: string;
  /** Bearer for POST /api/cron/checkin (the same value as the API's CRON_SECRET). */
  CRON_SECRET?: string;
  /** "on" to run the weekly agent check-in from the cron trigger; anything else leaves it off (it spends credit). */
  WEEKLY_CHECKIN?: string;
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
/** The one outside site allowed to frame a page (the owner's portfolio); keep in step with frontend/src/lib/csp.ts. */
export const FRAME_ANCESTORS = "'self' https://portfolio-n-lilac.vercel.app";
/** Only for HTML that arrives without the Next middleware's nonce CSP: limits framing, never blocks scripts. */
const FALLBACK_HTML_CSP = `frame-ancestors ${FRAME_ANCESTORS}; base-uri 'none'; object-src 'none'`;

const SECURITY_HEADERS: Record<string, string> = {
  "Strict-Transport-Security": "max-age=63072000; includeSubDomains; preload",
  // No X-Frame-Options: every answer carries a CSP frame-ancestors (pages: the portfolio site may frame them; API
  // answers: 'none'), and X-Frame-Options cannot name an allowed site.
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "Permissions-Policy":
    "camera=(), microphone=(), geolocation=(), payment=(), usb=(), serial=(), hid=(), midi=(), bluetooth=(), " +
    "display-capture=(), browsing-topics=(), accelerometer=(), gyroscope=(), magnetometer=(), xr-spatial-tracking=(), idle-detection=()",
  "Cross-Origin-Opener-Policy": "same-origin",
};

/** Headers that only tell an attacker what runs behind us (rndr-id and x-render-origin-server come from Render). */
const BANNER_HEADERS = ["server", "x-powered-by", "via", "x-cloud-trace-context", "alt-svc", "rndr-id", "x-render-origin-server"];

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
  if (isApiPath(path)) {
    h.set("Cross-Origin-Resource-Policy", "same-origin");
    // Most API answers (signed-in JSON: account, projects, reviews) come without any Cache-Control. Say no-store so
    // a browser or proxy never keeps them on disk. An API that chose its own (the SSE no-cache) is left alone.
    if (!h.has("cache-control")) h.set("Cache-Control", "no-store");
  }
  h.set("x-request-id", requestId);
  return out;
}

/**
 * The free Render service sleeps after 15 idle minutes and needs about a minute to start. While it starts, the
 * connection fails or Render answers with its own (non-JSON) 502/503/504 page. The browser gets one JSON answer it
 * understands instead: the web app shows "waking up" and retries reads after Retry-After. The API's own errors are
 * JSON (e.g. /api/ready's 503) and pass through unchanged.
 */
function isWakeUpAnswer(res: Response): boolean {
  const type = res.headers.get("content-type") ?? "";
  return (res.status === 502 || res.status === 503 || res.status === 504) && !type.includes("application/json");
}

const WAKE_RETRY_AFTER_S = 5;

function wakingUp(requestId: string): Response {
  return json(
    503,
    {
      detail: "The server is waking up (free hosting sleeps when idle). Try again in a moment.",
      code: "waking_up",
      request_id: requestId,
    },
    { "retry-after": String(WAKE_RETRY_AFTER_S) },
  );
}

/** Cron schedules, the same strings as wrangler.toml [triggers] crons (Cloudflare passes the matching one). */
export const KEEP_WARM_CRON = "*/10 * * * *"; // every 10 minutes: 5 minutes inside Render's 15-minute idle window
export const WEEKLY_CHECKIN_CRON = "0 9 * * MON";

/**
 * Cron Triggers. Keep-warm: GET /api/health (no database, exempt from the edge secret) so the Render service never
 * reaches its 15-minute idle sleep; 744 hours a month fits the 750 free instance hours. Weekly check-in: POST
 * /api/cron/checkin with the cron bearer, only when WEEKLY_CHECKIN is "on" because each check-in calls Claude.
 */
export async function handleScheduled(cron: string, env: Env, upstream: typeof fetch = fetch): Promise<void> {
  const api = parseOrigin(env.API_ORIGIN);
  const secret = env.EDGE_SECRET ?? "";
  if (!api || secret.length < MIN_SECRET_LENGTH) {
    console.error(JSON.stringify({ msg: "cron skipped: edge is not configured", cron }));
    return;
  }
  const headers = new Headers({ "x-pp-edge-secret": secret, "user-agent": "northstar-edge-cron" });
  let target: URL;
  let method = "GET";
  if (cron === KEEP_WARM_CRON) {
    target = new URL("/api/health", api);
  } else if (cron === WEEKLY_CHECKIN_CRON) {
    if (env.WEEKLY_CHECKIN !== "on") return;
    const bearer = env.CRON_SECRET ?? "";
    if (bearer.length < MIN_SECRET_LENGTH) {
      console.error(JSON.stringify({ msg: "weekly check-in skipped: CRON_SECRET is not set" }));
      return;
    }
    headers.set("authorization", `Bearer ${bearer}`);
    target = new URL("/api/cron/checkin", api);
    method = "POST";
  } else {
    return;
  }
  const started = Date.now();
  try {
    const res = await upstream(target.toString(), { method, headers, redirect: "manual", cache: "no-store" });
    console.log(JSON.stringify({ msg: "cron", cron, path: target.pathname, status: res.status, ms: Date.now() - started }));
  } catch (err) {
    console.error(JSON.stringify({ msg: "cron failed", cron, path: target.pathname, error: scrub(err) }));
  }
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
  // With the binding the URL's host is never resolved (the request goes straight to northstar-web); it only gives
  // fetch() an absolute URL and lets the Location rewrite below recognise the web app's own redirects.
  const web = env.WEB ? new URL("https://northstar-web.internal") : parseOrigin(env.WEB_ORIGIN);
  const secret = env.EDGE_SECRET ?? "";
  if (!api || !web || secret.length < MIN_SECRET_LENGTH) {
    return done(json(503, { detail: "Edge is not configured", request_id: requestId }));
  }

  const clientIp = request.headers.get("cf-connecting-ip");
  // Sign-in, sign-up and the one-click demo session: a burst limit per client IP before the API is reached.
  if (env.RATE_LIMITER && request.method === "POST" && (path.startsWith("/api/auth/") || path === "/api/demo/session")) {
    const { success } = await env.RATE_LIMITER.limit({ key: clientIp ?? "unknown" });
    if (!success) return done(json(429, { detail: "Too many attempts, try again shortly" }, { "retry-after": "10" }));
  }

  const toApi = isApiPath(path);
  const origin = toApi ? api : web;
  // Concatenate onto the fixed origin: `new URL("//evil.example/x", origin)` would make the PATH choose the host
  // (and send the edge secret there). Leading slashes/backslashes collapse to one, as browsers would read them.
  const target = new URL(origin.origin + "/" + path.replace(/^[/\\]+/, "") + url.search);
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
    res = await (!toApi && env.WEB ? env.WEB.fetch(target.toString(), init) : upstream(target.toString(), init));
  } catch (err) {
    console.error(JSON.stringify({ msg: "origin fetch failed", request_id: requestId, path, error: scrub(err) }));
    if (toApi) return done(wakingUp(requestId));
    return done(json(502, { detail: "Upstream unavailable", request_id: requestId }));
  }
  if (toApi && isWakeUpAnswer(res)) {
    console.log(JSON.stringify({ msg: "api waking up", request_id: requestId, status: res.status }));
    return done(wakingUp(requestId));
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
