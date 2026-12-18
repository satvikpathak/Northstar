import { describe, expect, it } from "vitest";
import { API_CSP, type Env, handle, isCacheable, isScannerPath, SCANNER_PATHS } from "../src/proxy";

const SECRET = "s".repeat(48);
const ENV: Env = {
  API_ORIGIN: "https://projectpilot-api-abc-as.a.run.app",
  WEB_ORIGIN: "https://projectpilot-web-abc-as.a.run.app",
  EDGE_SECRET: SECRET,
};

type Call = { url: string; init: RequestInit & { cf?: Record<string, unknown> } };

/** A fake origin: records every subrequest and answers with `reply` (or 200 "ok"). */
function origin(reply?: (url: string) => Response) {
  const calls: Call[] = [];
  const upstream = async (url: string | URL | Request, init?: RequestInit) => {
    calls.push({ url: String(url), init: (init ?? {}) as Call["init"] });
    return reply ? reply(String(url)) : new Response("ok", { headers: { "content-type": "text/plain" } });
  };
  return { calls, upstream: upstream as typeof fetch };
}

const req = (path: string, init: RequestInit = {}) => new Request(`https://pilot.example.workers.dev${path}`, init);

describe("routing", () => {
  it("sends /api and /api/* to the API origin, everything else to the web origin", async () => {
    const o = origin();
    await handle(req("/api"), ENV, o.upstream);
    await handle(req("/api/projects/3?x=1"), ENV, o.upstream);
    await handle(req("/projects/3?tab=plan"), ENV, o.upstream);
    await handle(req("/apiary"), ENV, o.upstream);
    expect(o.calls.map((c) => c.url)).toEqual([
      "https://projectpilot-api-abc-as.a.run.app/api",
      "https://projectpilot-api-abc-as.a.run.app/api/projects/3?x=1",
      "https://projectpilot-web-abc-as.a.run.app/projects/3?tab=plan",
      "https://projectpilot-web-abc-as.a.run.app/apiary",
    ]);
  });

  it("never follows redirects and forwards method and body", async () => {
    const o = origin();
    await handle(req("/api/auth/login", { method: "POST", body: "{}" }), ENV, o.upstream);
    expect(o.calls[0].init.method).toBe("POST");
    expect(o.calls[0].init.redirect).toBe("manual");
    expect(o.calls[0].init.body).toBeTruthy();
  });

  it("rewrites a Location that names an origin host back to the public host", async () => {
    const o = origin(
      () => new Response(null, { status: 307, headers: { location: "https://projectpilot-web-abc-as.a.run.app/login?next=%2F" } }),
    );
    const res = await handle(req("/dashboard"), ENV, o.upstream);
    expect(res.headers.get("location")).toBe("https://pilot.example.workers.dev/login?next=%2F");
  });

  it("leaves a Location to another host alone", async () => {
    const o = origin(() => new Response(null, { status: 302, headers: { location: "https://github.com/x" } }));
    const res = await handle(req("/x"), ENV, o.upstream);
    expect(res.headers.get("location")).toBe("https://github.com/x");
  });
});

describe("headers to the origin", () => {
  it("adds the edge secret, client ip, a fresh request id and the forwarded host; drops spoofed values", async () => {
    const o = origin();
    const res = await handle(
      req("/api/projects", {
        headers: {
          "cf-connecting-ip": "203.0.113.7",
          "x-pp-edge-secret": "guess",
          "x-pp-client-ip": "1.2.3.4",
          "x-request-id": "attacker-chosen",
          host: "evil.example",
        },
      }),
      ENV,
      o.upstream,
    );
    const h = new Headers(o.calls[0].init.headers);
    expect(h.get("x-pp-edge-secret")).toBe(SECRET);
    expect(h.get("x-pp-client-ip")).toBe("203.0.113.7");
    expect(h.get("x-request-id")).toMatch(/^[0-9a-f-]{36}$/);
    expect(h.get("x-request-id")).not.toBe("attacker-chosen");
    expect(h.get("x-forwarded-host")).toBe("pilot.example.workers.dev");
    expect(h.get("x-forwarded-proto")).toBe("https");
    expect(h.get("host")).toBeNull();
    expect(res.headers.get("x-request-id")).toBe(h.get("x-request-id"));
  });

  it("removes a client-sent x-pp-client-ip when there is no cf-connecting-ip", async () => {
    const o = origin();
    await handle(req("/api/x", { headers: { "x-pp-client-ip": "1.2.3.4" } }), ENV, o.upstream);
    expect(new Headers(o.calls[0].init.headers).get("x-pp-client-ip")).toBeNull();
  });
});

describe("blocked before the origin", () => {
  it.each([
    "/.env",
    "/.env.production",
    "/.git/config",
    "/.gitignore",
    "/wp-admin/setup.php",
    "/wp-login.php",
    "/xmlrpc.php",
    "/phpmyadmin/",
    "/.aws/credentials",
    "/.ssh/id_rsa",
    "/server-status",
    "/actuator/env",
    "/index.php",
    "/cgi-bin/luci",
    "/config.json",
    "/.DS_Store",
    "/vendor/phpunit/phpunit/src/Util/PHP/eval-stdin.php",
    "/api/.env",
    "/.ENV",
  ])("%s is a bare 404 that never reaches the origin", async (path) => {
    const o = origin();
    const res = await handle(req(path), ENV, o.upstream);
    expect(res.status).toBe(404);
    expect(o.calls).toHaveLength(0);
    expect(res.headers.get("strict-transport-security")).toContain("max-age=63072000");
  });

  it("does not block real app paths", () => {
    for (const p of ["/", "/login", "/projects/3/plan", "/api/health", "/_next/static/chunks/app.js", "/environment"]) {
      expect(isScannerPath(p)).toBe(false);
    }
    expect(SCANNER_PATHS.length).toBeGreaterThan(5);
  });

  it("redirects http to https with 301", async () => {
    const o = origin();
    const res = await handle(new Request("http://pilot.example.workers.dev/login?x=1"), ENV, o.upstream);
    expect(res.status).toBe(301);
    expect(res.headers.get("location")).toBe("https://pilot.example.workers.dev/login?x=1");
    expect(o.calls).toHaveLength(0);
  });

  it("refuses methods outside the allowlist (WebDAV, etc.) with 405", async () => {
    const o = origin();
    const res = await handle(req("/api/health", { method: "PROPFIND" }), ENV, o.upstream);
    expect(res.status).toBe(405);
    expect(o.calls).toHaveLength(0);
  });

  it("refuses a body over 25 MB with 413", async () => {
    const o = origin();
    const res = await handle(
      req("/api/projects/1/submissions", { method: "POST", headers: { "content-length": String(26 * 1024 * 1024) }, body: "x" }),
      ENV,
      o.upstream,
    );
    expect(res.status).toBe(413);
    expect(o.calls).toHaveLength(0);
  });

  it.each([
    ["no origins", { EDGE_SECRET: SECRET }],
    ["placeholder origin", { ...ENV, API_ORIGIN: "https://REPLACE-with-the-api-run.app-URL" }],
    ["plain http to a public host", { ...ENV, WEB_ORIGIN: "http://projectpilot-web.a.run.app" }],
    ["not a URL", { ...ENV, API_ORIGIN: "nope" }],
    ["no edge secret", { ...ENV, EDGE_SECRET: undefined }],
    ["short edge secret", { ...ENV, EDGE_SECRET: "short" }],
  ])("fails closed with 503 when misconfigured (%s)", async (_name, env) => {
    const o = origin();
    const res = await handle(req("/"), env as Env, o.upstream);
    expect(res.status).toBe(503);
    expect(o.calls).toHaveLength(0);
  });

  it("answers 502 without the origin URL when the web origin fetch throws (the API answers waking_up instead)", async () => {
    const upstream = (async () => {
      throw new Error("connect failed to https://projectpilot-web-abc-as.a.run.app");
    }) as unknown as typeof fetch;
    const res = await handle(req("/projects"), ENV, upstream);
    expect(res.status).toBe(502);
    const body = await res.text();
    expect(body).not.toContain("run.app");
    expect(JSON.parse(body).request_id).toBe(res.headers.get("x-request-id"));
  });

  it("rate-limits auth POSTs when the RATE_LIMITER binding is present", async () => {
    const o = origin();
    const keys: string[] = [];
    const env: Env = { ...ENV, RATE_LIMITER: { limit: async ({ key }) => (keys.push(key), { success: false }) } };
    const res = await handle(
      req("/api/auth/login", { method: "POST", body: "{}", headers: { "cf-connecting-ip": "203.0.113.9" } }),
      env,
      o.upstream,
    );
    expect(res.status).toBe(429);
    expect(keys).toEqual(["203.0.113.9"]);
    expect(o.calls).toHaveLength(0);
    // A GET, or a non-auth path, never consults the limiter.
    await handle(req("/api/auth/me"), env, o.upstream);
    await handle(req("/api/projects", { method: "POST", body: "{}" }), env, o.upstream);
    expect(keys).toHaveLength(1);
  });

  it("rate-limits the one-click demo session like sign-in", async () => {
    const o = origin();
    const keys: string[] = [];
    const env: Env = { ...ENV, RATE_LIMITER: { limit: async ({ key }) => (keys.push(key), { success: false }) } };
    const res = await handle(
      req("/api/demo/session", { method: "POST", body: "{}", headers: { "cf-connecting-ip": "203.0.113.7" } }),
      env,
      o.upstream,
    );
    expect(res.status).toBe(429);
    expect(keys).toEqual(["203.0.113.7"]);
    expect(o.calls).toHaveLength(0);
  });
});

describe("response headers", () => {
  it("sets the security headers and strips origin banners", async () => {
    const o = origin(
      () =>
        new Response("{}", {
          headers: {
            "content-type": "application/json",
            server: "Google Frontend",
            "x-powered-by": "Next.js",
            via: "1.1 google",
            "x-cloud-trace-context": "abc",
            "x-envoy-upstream-service-time": "3",
            "alt-svc": "h3=\":443\"",
          },
        }),
    );
    const res = await handle(req("/api/projects"), ENV, o.upstream);
    expect(res.headers.get("strict-transport-security")).toBe("max-age=63072000; includeSubDomains; preload");
    // Framing is governed by CSP frame-ancestors alone (X-Frame-Options cannot name an allowed site).
    expect(res.headers.get("x-frame-options")).toBeNull();
    expect(res.headers.get("x-content-type-options")).toBe("nosniff");
    expect(res.headers.get("referrer-policy")).toBe("strict-origin-when-cross-origin");
    expect(res.headers.get("permissions-policy")).toContain("camera=()");
    expect(res.headers.get("cross-origin-opener-policy")).toBe("same-origin");
    expect(res.headers.get("cross-origin-resource-policy")).toBe("same-origin");
    expect(res.headers.get("content-security-policy")).toBe(API_CSP);
    for (const h of ["server", "x-powered-by", "via", "x-cloud-trace-context", "x-envoy-upstream-service-time", "alt-svc"]) {
      expect(res.headers.get(h)).toBeNull();
    }
  });

  it("strips the Render origin banners (rndr-id, x-render-origin-server)", async () => {
    const o = origin(
      () =>
        new Response("{}", {
          headers: { "content-type": "application/json", "rndr-id": "5418a20a-ea15-448d", "x-render-origin-server": "Render" },
        }),
    );
    const res = await handle(req("/api/health"), ENV, o.upstream);
    expect(res.headers.get("rndr-id")).toBeNull();
    expect(res.headers.get("x-render-origin-server")).toBeNull();
  });

  it("keeps the nonce CSP the Next middleware put on an HTML page", async () => {
    const csp = "default-src self; script-src self nonce-abc strict-dynamic";
    const o = origin(() => new Response("<html></html>", { headers: { "content-type": "text/html; charset=utf-8", "content-security-policy": csp } }));
    const res = await handle(req("/dashboard"), ENV, o.upstream);
    expect(res.headers.get("content-security-policy")).toBe(csp);
    expect(res.headers.get("cross-origin-resource-policy")).toBeNull();
  });

  it("adds a script-safe fallback CSP to HTML that arrives without one", async () => {
    const o = origin(() => new Response("<html></html>", { headers: { "content-type": "text/html" } }));
    const res = await handle(req("/"), ENV, o.upstream);
    expect(res.headers.get("content-security-policy")).toBe(
      "frame-ancestors 'self' https://portfolio-n-lilac.vercel.app; base-uri 'none'; object-src 'none'",
    );
    expect(res.headers.get("x-frame-options")).toBeNull();
  });

  it("never lets anything frame an API answer", async () => {
    const o = origin(() => new Response("{}", { headers: { "content-type": "application/json" } }));
    const res = await handle(req("/api/health"), ENV, o.upstream);
    expect(res.headers.get("content-security-policy")).toContain("frame-ancestors 'none'");
  });
});

describe("caching", () => {
  it("allowlists hashed build assets, fonts and images only", () => {
    expect(isCacheable("GET", "/_next/static/chunks/main-abc.js")).toBe(true);
    expect(isCacheable("HEAD", "/_next/static/css/a.css")).toBe(true);
    expect(isCacheable("GET", "/fonts/geist.woff2")).toBe(true);
    expect(isCacheable("GET", "/logo.svg")).toBe(true);
    expect(isCacheable("GET", "/favicon.ico")).toBe(true);
    expect(isCacheable("POST", "/_next/static/chunks/main-abc.js")).toBe(false);
    expect(isCacheable("GET", "/")).toBe(false);
    expect(isCacheable("GET", "/dashboard")).toBe(false);
    expect(isCacheable("GET", "/api/projects")).toBe(false);
    expect(isCacheable("GET", "/api/export.png")).toBe(false);
    expect(isCacheable("GET", "/_next/image")).toBe(false);
  });

  it("asks Cloudflare to cache allowlisted assets by the origin Cache-Control (no fixed TTL)", async () => {
    const o = origin();
    await handle(req("/_next/static/chunks/main-abc.js"), ENV, o.upstream);
    expect(o.calls[0].init.cf).toEqual({ cacheEverything: true });
    expect(o.calls[0].init.cache).toBeUndefined();
  });

  it("passes pages and /api straight through with cache: no-store and no cf cache settings", async () => {
    const o = origin();
    await handle(req("/dashboard"), ENV, o.upstream);
    await handle(req("/api/projects"), ENV, o.upstream);
    for (const c of o.calls) {
      expect(c.init.cache).toBe("no-store");
      expect(c.init.cf).toBeUndefined();
    }
  });

  it("never rewrites the origin Cache-Control (private/no-store stays as sent)", async () => {
    const o = origin(() => new Response("x", { headers: { "cache-control": "private, no-store", "content-type": "image/png" } }));
    const res = await handle(req("/avatar.png"), ENV, o.upstream);
    expect(res.headers.get("cache-control")).toBe("private, no-store");
  });
});

describe("api cache-control", () => {
  it("adds no-store to an /api answer that came without any Cache-Control (signed-in JSON must not be stored)", async () => {
    const o = origin(() => new Response('{"email":"a@b.c"}', { headers: { "content-type": "application/json" } }));
    for (const path of ["/api/auth/me", "/api/projects/3", "/api"]) {
      const res = await handle(req(path, { headers: { authorization: "Bearer t" } }), ENV, o.upstream);
      expect(res.headers.get("cache-control")).toBe("no-store");
    }
  });

  it("keeps a Cache-Control the API chose itself (the SSE no-cache, an export no-store)", async () => {
    const o = origin(() => new Response("x", { headers: { "content-type": "text/event-stream", "cache-control": "no-cache" } }));
    const res = await handle(req("/api/agents/runs/1/events"), ENV, o.upstream);
    expect(res.headers.get("cache-control")).toBe("no-cache");
  });

  it("the edge's own /api answers are no-store too (405, 413, waking_up)", async () => {
    const o = origin(() => { throw new Error("connection refused"); });
    expect((await handle(req("/api/x", { method: "PROPFIND" }), ENV, o.upstream)).headers.get("cache-control")).toBe("no-store");
    const big = req("/api/x", { method: "POST", headers: { "content-length": String(26 * 1024 * 1024) } });
    expect((await handle(big, ENV, o.upstream)).headers.get("cache-control")).toBe("no-store");
    const waking = await handle(req("/api/projects"), ENV, o.upstream);
    expect(waking.status).toBe(503);
    expect(waking.headers.get("cache-control")).toBe("no-store");
  });

  it("does not touch pages or assets that came without Cache-Control", async () => {
    const o = origin(() => new Response("x", { headers: { "content-type": "image/png" } }));
    const res = await handle(req("/landing/a.png"), ENV, o.upstream);
    expect(res.headers.get("cache-control")).toBeNull();
  });
});

describe("server-sent events", () => {
  it("streams text/event-stream chunk by chunk, without waiting for the whole body", async () => {
    let release!: () => void;
    const gate = new Promise<void>((r) => (release = r));
    let secondSent = false;
    const enc = new TextEncoder();
    const body = new ReadableStream<Uint8Array>({
      async start(controller) {
        controller.enqueue(enc.encode("event: token\ndata: one\n\n"));
        await gate; // the second chunk only exists after the test has read the first one
        secondSent = true;
        controller.enqueue(enc.encode("event: token\ndata: two\n\n"));
        controller.close();
      },
    });
    const o = origin(() => new Response(body, { headers: { "content-type": "text/event-stream", "cache-control": "no-cache" } }));
    const res = await handle(req("/api/agents/runs", { method: "POST", body: "{}" }), ENV, o.upstream);
    expect(res.headers.get("content-type")).toBe("text/event-stream");
    expect(res.headers.get("cache-control")).toBe("no-cache");
    const reader = res.body!.getReader();
    const first = await reader.read();
    expect(new TextDecoder().decode(first.value)).toBe("event: token\ndata: one\n\n");
    expect(secondSent).toBe(false);
    release();
    const second = await reader.read();
    expect(new TextDecoder().decode(second.value)).toBe("event: token\ndata: two\n\n");
    expect((await reader.read()).done).toBe(true);
  });
});
