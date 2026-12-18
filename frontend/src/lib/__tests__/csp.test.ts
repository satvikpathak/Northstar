import { describe, expect, it } from "vitest";
import { apiOriginFor, newNonce, pageCsp, isFrameablePath } from "../csp";

const directive = (csp: string, name: string) =>
  csp
    .split(";")
    .map((d) => d.trim())
    .find((d) => d === name || d.startsWith(`${name} `));

describe("pageCsp", () => {
  const prod = pageCsp({ nonce: "abc123", dev: false });

  it("allows scripts only by nonce + strict-dynamic, never unsafe-inline", () => {
    expect(directive(prod, "script-src")).toBe("script-src 'self' 'nonce-abc123' 'strict-dynamic'");
    expect(prod).not.toMatch(/script-src[^;]*unsafe-inline/);
    expect(prod).not.toContain("unsafe-eval");
  });

  it("adds unsafe-eval only in development", () => {
    const dev = pageCsp({ nonce: "n", dev: true });
    expect(directive(dev, "script-src")).toContain("'unsafe-eval'");
    expect(directive(dev, "upgrade-insecure-requests")).toBeUndefined();
  });

  it("locks framing, base, objects, forms and frames", () => {
    // Only the portfolio site may frame the app (and the app itself).
    expect(directive(prod, "frame-ancestors")).toBe("frame-ancestors 'self' https://portfolio-n-lilac.vercel.app");
    expect(directive(prod, "frame-src")).toBe("frame-src 'none'");
    expect(directive(prod, "base-uri")).toBe("base-uri 'none'");
    expect(directive(prod, "object-src")).toBe("object-src 'none'");
    expect(directive(prod, "form-action")).toBe("form-action 'self'");
    expect(directive(prod, "default-src")).toBe("default-src 'self'");
    expect(directive(prod, "upgrade-insecure-requests")).toBe("upgrade-insecure-requests");
  });

  it("never lets another site frame the pages that change keys, accounts or admin settings", () => {
    const locked = pageCsp({ nonce: "n", dev: false, frameable: false });
    expect(directive(locked, "frame-ancestors")).toBe("frame-ancestors 'self'");
    for (const path of ["/settings", "/settings/", "/admin/agents", "/welcome"]) expect(isFrameablePath(path)).toBe(false);
    for (const path of ["/", "/login", "/register", "/dashboard", "/projects/4", "/faculty", "/settingsx"]) {
      expect(isFrameablePath(path)).toBe(true);
    }
  });

  it("keeps connect-src same-origin unless an absolute API origin is given", () => {
    expect(directive(prod, "connect-src")).toBe("connect-src 'self'");
    const withApi = pageCsp({ nonce: "n", dev: true, apiOrigin: "http://localhost:8000" });
    expect(directive(withApi, "connect-src")).toBe("connect-src 'self' http://localhost:8000");
  });
});

describe("apiOriginFor", () => {
  it("is null for a same-origin (relative) API base", () => {
    expect(apiOriginFor("")).toBeNull();
    expect(apiOriginFor("/api")).toBeNull();
  });
  it("returns only the origin of an absolute API URL", () => {
    expect(apiOriginFor("http://localhost:8000")).toBe("http://localhost:8000");
    expect(apiOriginFor("https://api.example.com/base/")).toBe("https://api.example.com");
  });
  it("rejects values that could smuggle extra CSP sources", () => {
    expect(apiOriginFor("https://a.example.com; script-src *")).toBeNull();
    expect(apiOriginFor("https://a.example.com 'unsafe-inline'")).toBeNull();
    expect(apiOriginFor("javascript:alert(1)")).toBeNull();
  });
});

describe("newNonce", () => {
  it("is 128 random bits in base64 and fresh each call", () => {
    const a = newNonce();
    const b = newNonce();
    expect(a).toMatch(/^[A-Za-z0-9+/]{22}==$/);
    expect(a).not.toBe(b);
  });
});
