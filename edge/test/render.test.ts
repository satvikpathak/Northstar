import { describe, expect, it, vi } from "vitest";
import { type Env, handle, handleScheduled, KEEP_WARM_CRON, WEEKLY_CHECKIN_CRON } from "../src/proxy";

const SECRET = "s".repeat(48);
const CRON = "c".repeat(48);
const API = "https://northstar-api.onrender.com";
const req = (path: string, init: RequestInit = {}) => new Request(`https://northstar-edge.example.workers.dev${path}`, init);

type Call = { url: string; init: RequestInit };
function recorder(reply: (url: string) => Response | Promise<Response> = () => new Response("ok")) {
  const calls: Call[] = [];
  const fn = async (url: string | URL | Request, init?: RequestInit) => {
    const u = url instanceof Request ? url.url : String(url);
    calls.push({ url: u, init: init ?? {} });
    return reply(u);
  };
  return { calls, fn };
}

/** The web Worker behind a service binding (northstar-web has no public URL). */
function binding(reply?: (url: string) => Response) {
  const r = recorder(reply);
  return { calls: r.calls, fetcher: { fetch: r.fn } as unknown as Fetcher };
}

describe("web through the service binding", () => {
  it("sends pages to the WEB binding with the edge secret, /api to the API origin", async () => {
    const web = binding();
    const api = recorder();
    const env: Env = { API_ORIGIN: API, WEB: web.fetcher, EDGE_SECRET: SECRET };
    await handle(req("/projects/3?tab=plan"), env, api.fn);
    await handle(req("/api/projects"), env, api.fn);
    expect(web.calls.map((c) => new URL(c.url).pathname + new URL(c.url).search)).toEqual(["/projects/3?tab=plan"]);
    expect(new Headers(web.calls[0].init.headers).get("x-pp-edge-secret")).toBe(SECRET);
    expect(api.calls.map((c) => c.url)).toEqual([`${API}/api/projects`]);
  });

  it("fails closed when neither the WEB binding nor WEB_ORIGIN is set", async () => {
    const api = recorder();
    const res = await handle(req("/"), { API_ORIGIN: API, EDGE_SECRET: SECRET }, api.fn);
    expect(res.status).toBe(503);
    expect(api.calls).toHaveLength(0);
  });
});

describe("Render waking up", () => {
  const env: Env = { API_ORIGIN: API, WEB: binding().fetcher, EDGE_SECRET: SECRET };

  it("turns a non-JSON 502/503/504 from the API into a JSON waking_up 503 with Retry-After", async () => {
    for (const status of [502, 503, 504]) {
      const api = recorder(() => new Response("<html>Service waking up</html>", { status, headers: { "content-type": "text/html" } }));
      const res = await handle(req("/api/projects"), env, api.fn);
      expect(res.status).toBe(503);
      expect(res.headers.get("retry-after")).toBe("5");
      expect(res.headers.get("content-type")).toContain("application/json");
      expect(await res.json()).toMatchObject({ code: "waking_up" });
    }
  });

  it("passes the API's own JSON 503 through unchanged (e.g. /api/ready when the database is down)", async () => {
    const api = recorder(
      () => new Response(JSON.stringify({ status: "unavailable", db: false }), { status: 503, headers: { "content-type": "application/json" } }),
    );
    const res = await handle(req("/api/ready"), env, api.fn);
    expect(res.status).toBe(503);
    expect(await res.json()).toEqual({ status: "unavailable", db: false });
  });

  it("answers waking_up when the API connection fails, but 502 for the web Worker", async () => {
    const failing = recorder(() => Promise.reject(new Error(`connect failed ${API}`)));
    const res = await handle(req("/api/projects"), env, failing.fn);
    expect(res.status).toBe(503);
    const body = (await res.json()) as Record<string, unknown>;
    expect(body.code).toBe("waking_up");
    expect(JSON.stringify(body)).not.toContain("onrender");
    const brokenWeb = { fetch: () => Promise.reject(new Error("boom")) } as unknown as Fetcher;
    const page = await handle(req("/"), { ...env, WEB: brokenWeb }, recorder().fn);
    expect(page.status).toBe(502);
  });
});

describe("cron triggers", () => {
  const base: Env = { API_ORIGIN: API, EDGE_SECRET: SECRET, CRON_SECRET: CRON };

  it("keep-warm GETs /api/health on the API origin", async () => {
    const api = recorder(() => new Response('{"status":"ok"}'));
    await handleScheduled(KEEP_WARM_CRON, base, api.fn);
    expect(api.calls.map((c) => [c.init.method ?? "GET", c.url])).toEqual([["GET", `${API}/api/health`]]);
  });

  it("keep-warm leaves at most 10 minutes between pings, 5 minutes inside Render's 15-minute idle sleep", () => {
    // "*/N" fires at the minutes 0, N, 2N ... of every hour; the gap across the hour counts too. */14 fired at
    // :00, :14, :28, :42, :56: 14-minute gaps, only 1 minute of margin for a late or failed ping.
    const step = /^\*\/(\d+) \* \* \* \*$/.exec(KEEP_WARM_CRON);
    expect(step).not.toBeNull();
    const n = Number(step![1]);
    const minutes = Array.from({ length: Math.ceil(60 / n) }, (_, i) => i * n);
    const gaps = minutes.map((m, i) => (i + 1 < minutes.length ? minutes[i + 1] : 60 + minutes[0]) - m);
    expect(Math.max(...gaps)).toBeLessThanOrEqual(10);
  });

  it("the weekly check-in is off unless WEEKLY_CHECKIN=on (each check-in spends Claude API credit)", async () => {
    const api = recorder();
    await handleScheduled(WEEKLY_CHECKIN_CRON, base, api.fn);
    expect(api.calls).toHaveLength(0);
  });

  it("the weekly check-in POSTs /api/cron/checkin with the cron bearer and the edge secret", async () => {
    const api = recorder(() => new Response('{"nudges":0}'));
    await handleScheduled(WEEKLY_CHECKIN_CRON, { ...base, WEEKLY_CHECKIN: "on" }, api.fn);
    expect(api.calls).toHaveLength(1);
    expect(api.calls[0].url).toBe(`${API}/api/cron/checkin`);
    expect(api.calls[0].init.method).toBe("POST");
    const h = new Headers(api.calls[0].init.headers);
    expect(h.get("authorization")).toBe(`Bearer ${CRON}`);
    expect(h.get("x-pp-edge-secret")).toBe(SECRET);
  });

  it("does nothing (and never calls out) when the API origin or a secret is missing", async () => {
    const api = recorder();
    const log = vi.spyOn(console, "error").mockImplementation(() => {});
    await handleScheduled(KEEP_WARM_CRON, { EDGE_SECRET: SECRET }, api.fn);
    await handleScheduled(WEEKLY_CHECKIN_CRON, { API_ORIGIN: API, EDGE_SECRET: SECRET, WEEKLY_CHECKIN: "on" }, api.fn);
    expect(api.calls).toHaveLength(0);
    log.mockRestore();
  });

  it("an unknown schedule calls nothing", async () => {
    const api = recorder();
    await handleScheduled("0 0 1 1 *", base, api.fn);
    expect(api.calls).toHaveLength(0);
  });
});

describe("the path can never choose the host", () => {
  it("keeps //evil.example/x on the web origin (with WEB_ORIGIN the edge secret must not leave)", async () => {
    const o = recorder();
    const env: Env = { API_ORIGIN: API, WEB_ORIGIN: "https://web.example.test", EDGE_SECRET: SECRET };
    await handle(new Request("https://northstar-edge.example.workers.dev//evil.example/x?q=1"), env, o.fn);
    await handle(new Request("https://northstar-edge.example.workers.dev/\\evil.example/y"), env, o.fn);
    for (const c of o.calls) expect(new URL(c.url).host).toBe("web.example.test");
    expect(o.calls.map((c) => new URL(c.url).pathname + new URL(c.url).search)).toEqual(["/evil.example/x?q=1", "/evil.example/y"]);
  });

  it("keeps //evil.example on the web Worker's internal host through the binding", async () => {
    const web = binding();
    await handle(new Request("https://northstar-edge.example.workers.dev//evil.example/x"), { API_ORIGIN: API, WEB: web.fetcher, EDGE_SECRET: SECRET }, recorder().fn);
    expect(new URL(web.calls[0].url).host).toBe("northstar-web.internal");
  });
});
