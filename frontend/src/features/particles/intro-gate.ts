/**
 * When the landing page plays the particle intro.
 *
 * The page starts black (the curtain). A CSS-only fallback fades the curtain after a delay, so the page still
 * reveals itself if JavaScript never runs. When the script hydrates while the curtain is still fully black, it
 * "holds" the curtain (stops the fallback) and loads the font and the engine; the intro plays if they arrive within
 * INTRO_HOLD_MAX_MS. Before, the rule was "the engine is ready within 1.4 s of navigation start", which a real
 * network never met: the live site's first byte alone took about 1.2 s, so the intro was always skipped.
 */

/** The longest the black curtain is held while the font and the engine load. Past it the page shows settled. */
export const INTRO_HOLD_MAX_MS = 4000;

export interface HoldInput {
  /** Computed opacity of the curtain when the script hydrates (1 = the fallback fade has not started). */
  curtainOpacity: number;
  /** The URL points at a section (#how, ...): start settled there. */
  hash: string;
  reducedMotion: boolean;
  webgl2: boolean;
}

/** True when the script may hold the curtain for the intro. */
export function canHoldForIntro({ curtainOpacity, hash, reducedMotion, webgl2 }: HoldInput): boolean {
  return !reducedMotion && webgl2 && !hash && curtainOpacity >= 0.999;
}

/** True when the engine arrived soon enough after the hold began to still play the intro. */
export function introStillWanted(heldAtMs: number, nowMs: number): boolean {
  return nowMs - heldAtMs <= INTRO_HOLD_MAX_MS;
}
