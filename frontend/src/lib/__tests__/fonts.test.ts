import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

/**
 * The root layout's font declarations. A font with `preload: true` (next/font's default) is downloaded at high
 * priority on EVERY page, the landing page and the sign-in page included. Only the faces those first pages show may
 * be preloaded: the monospace face is mostly used on signed-in pages (on the landing only for the small code text on
 * the cube's back face), so it must not be.
 */
const layout = readFileSync(path.join(__dirname, "../../app/layout.tsx"), "utf8");

/** The options object of the localFont(...) call whose `variable` is the given CSS variable. */
function fontOptions(variable: string): string {
  const calls = layout.match(/localFont\(\{[\s\S]*?\}\);/g) ?? [];
  const call = calls.find((c) => c.includes(`variable: "${variable}"`));
  if (!call) throw new Error(`no localFont call with variable ${variable} in layout.tsx`);
  return call;
}

describe("root layout fonts", () => {
  it("does not use the geist package's GeistMono export (it preloads 71 kB on every page)", () => {
    expect(layout).not.toMatch(/from\s+["']geist\/font\/mono["']/);
  });

  it("declares the monospace face without preload", () => {
    expect(fontOptions("--font-geist-mono")).toMatch(/preload:\s*false/);
  });

  it("still preloads the faces the landing page shows first (UI text and the wordmark)", () => {
    expect(fontOptions("--font-funnel")).toMatch(/preload:\s*true/);
    expect(fontOptions("--font-unbounded")).toMatch(/preload:\s*true/);
  });
});
