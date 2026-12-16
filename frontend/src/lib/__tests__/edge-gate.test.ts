import { describe, expect, it } from "vitest";
import { edgeGate, sameSecret } from "../edge-gate";

const SECRET = "s".repeat(40);
const req = (over: Partial<Parameters<typeof edgeGate>[0]> = {}) => ({
  method: "GET",
  host: "projectpilot-web-xyz-as.a.run.app",
  pathname: "/dashboard",
  search: "",
  provided: null as string | null,
  env: { EDGE_SECRET: SECRET, DEPLOY_ENV: "production" } as Record<string, string | undefined>,
  ...over,
});

describe("edgeGate", () => {
  it("passes a request that carries the edge secret", () => {
    expect(edgeGate(req({ provided: SECRET }))).toEqual({ pass: true });
  });

  it("refuses a request without the secret with 403", () => {
    expect(edgeGate(req())).toMatchObject({ pass: false, status: 403 });
  });

  it("refuses a wrong secret, a prefix of it, and a longer value", () => {
    for (const provided of ["x".repeat(40), SECRET.slice(0, 39), SECRET + "s", ""]) {
      expect(edgeGate(req({ provided }))).toMatchObject({ pass: false, status: 403 });
    }
  });

  it("gates every path: no health or asset exemption on the web origin", () => {
    for (const pathname of ["/", "/_next/static/chunks/a.js", "/favicon.ico", "/api/health", "/login"]) {
      expect(edgeGate(req({ pathname }))).toMatchObject({ pass: false });
    }
  });

  it("fails closed with 503 on a production deploy with no or a short secret", () => {
    expect(edgeGate(req({ env: { DEPLOY_ENV: "production" } }))).toMatchObject({ pass: false, status: 503 });
    expect(edgeGate(req({ env: { DEPLOY_ENV: "production", EDGE_SECRET: "short" }, provided: "short" }))).toMatchObject({
      pass: false,
      status: 503,
    });
  });

  it("is open in development when no secret is configured", () => {
    expect(edgeGate(req({ env: {} }))).toEqual({ pass: true });
  });

  it("redirects a GET on another host to PUBLIC_URL with the same path and query (308)", () => {
    const r = edgeGate(req({ search: "?tab=plan", env: { EDGE_SECRET: SECRET, PUBLIC_URL: "https://pp.example.com" } }));
    expect(r).toEqual({ pass: false, status: 308, location: "https://pp.example.com/dashboard?tab=plan" });
  });

  it("never builds an open redirect from a protocol-relative path", () => {
    const r = edgeGate(req({ pathname: "//evil.example/x", env: { EDGE_SECRET: SECRET, PUBLIC_URL: "https://pp.example.com" } }));
    expect(r).toMatchObject({ status: 308, location: "https://pp.example.com/evil.example/x" });
    const r2 = edgeGate(req({ pathname: "/\\evil.example", env: { EDGE_SECRET: SECRET, PUBLIC_URL: "https://pp.example.com" } }));
    expect((r2 as { location: string }).location.startsWith("https://pp.example.com/")).toBe(true);
  });

  it("answers 403, not a redirect loop, when the request is already on the public host", () => {
    const r = edgeGate(req({ host: "pp.example.com", env: { EDGE_SECRET: SECRET, PUBLIC_URL: "https://pp.example.com" } }));
    expect(r).toMatchObject({ pass: false, status: 403 });
  });

  it("does not redirect writes", () => {
    const r = edgeGate(req({ method: "POST", env: { EDGE_SECRET: SECRET, PUBLIC_URL: "https://pp.example.com" } }));
    expect(r).toMatchObject({ pass: false, status: 403 });
  });

  it("ignores a PUBLIC_URL that is not an https origin", () => {
    const r = edgeGate(req({ env: { EDGE_SECRET: SECRET, PUBLIC_URL: "javascript:alert(1)" } }));
    expect(r).toMatchObject({ pass: false, status: 403 });
  });
});

describe("sameSecret", () => {
  it("compares exactly", () => {
    expect(sameSecret("abc", "abc")).toBe(true);
    expect(sameSecret("abc", "abd")).toBe(false);
    expect(sameSecret("abc", "abcd")).toBe(false);
  });
});
