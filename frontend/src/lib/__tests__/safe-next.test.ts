import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({ useRouter: () => ({}), usePathname: () => "/" }));

const ORIGIN = "https://northstar-edge.example.workers.dev";

describe("safeNext: ?next= can only stay on this site (open redirect)", () => {
  beforeEach(() => vi.stubGlobal("window", { location: { origin: ORIGIN } }));
  afterEach(() => vi.unstubAllGlobals());

  it.each([
    "https://evil.example/",
    "//evil.example/",
    "/\\evil.example/",
    "\\\\evil.example",
    "/\t/evil.example",
    "/a/..//evil.example",
    "/%2e%2e//evil.example",
    "javascript:alert(1)",
    "  /dashboard",
    "",
  ])("never leaves the site: %j", async (next) => {
    const { safeNext } = await import("@/lib/auth");
    const out = safeNext(next);
    // Either refused, or a path on this site that no browser can read as protocol-relative.
    if (out !== null) {
      expect(out.startsWith("/") && !out.startsWith("//") && !out.includes("\\")).toBe(true);
      expect(new URL(out, ORIGIN).origin).toBe(ORIGIN);
    }
  });

  it("keeps a normal in-site path with its query", async () => {
    const { safeNext } = await import("@/lib/auth");
    expect(safeNext("/projects/3/plan?tab=x")).toBe("/projects/3/plan?tab=x");
  });
});
