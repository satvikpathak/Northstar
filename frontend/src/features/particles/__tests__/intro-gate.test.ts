import { describe, expect, it } from "vitest";
import { INTRO_HOLD_MAX_MS, canHoldForIntro, introStillWanted } from "../intro-gate";

const base = { curtainOpacity: 1, hash: "", reducedMotion: false, webgl2: true };

describe("canHoldForIntro", () => {
  it("holds while the curtain is still black, however late the page arrived", () => {
    expect(canHoldForIntro(base)).toBe(true);
  });
  it("does not hold once the CSS fallback has started fading", () => {
    expect(canHoldForIntro({ ...base, curtainOpacity: 0.7 })).toBe(false);
  });
  it("does not hold for a section link, reduced motion or no WebGL2", () => {
    expect(canHoldForIntro({ ...base, hash: "#how" })).toBe(false);
    expect(canHoldForIntro({ ...base, reducedMotion: true })).toBe(false);
    expect(canHoldForIntro({ ...base, webgl2: false })).toBe(false);
  });
});

describe("introStillWanted", () => {
  it("plays the intro when the engine arrives within the hold budget", () => {
    // The live site: hydration at about 1.9 s after navigation, engine ready about 0.8 s later. The old 1.4 s rule skipped this.
    expect(introStillWanted(1900, 2700)).toBe(true);
  });
  it("gives up past the budget", () => {
    expect(introStillWanted(1000, 1000 + INTRO_HOLD_MAX_MS + 1)).toBe(false);
  });
});
