/**
 * Measured curves of the reference intro, sampled every frame (30 fps) and replayed by linear interpolation,
 * plus the easing helpers the engine and the landing page share.
 */
import { PARTICLE_CONFIG } from "./config";

const T = PARTICLE_CONFIG.timeline;

export const clamp01 = (x: number) => (x < 0 ? 0 : x > 1 ? 1 : x);
export const smoothstep = (a: number, b: number, x: number) => {
  const t = clamp01((x - a) / (b - a));
  return t * t * (3 - 2 * t);
};
export const easeInOutCubic = (x: number) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2);
export const easeOutQuad = (x: number) => 1 - (1 - x) * (1 - x);

/**
 * Background grey level, 0..239 (#efefef), per reference frame from 4.00 s. Read from the frames with a pixel probe
 * at (150, 600). Normalised to 0..1 below.
 */
const BG_SAMPLES = [0, 1, 8, 15, 23, 31, 47, 64, 82, 100, 119, 138, 153, 167, 179, 192, 201, 208, 214, 220, 223, 227, 230, 232, 235, 237, 238, 239];
const BG_START = 4.0;

function lut(samples: readonly number[], start: number, fps: number, t: number): number {
  const f = (t - start) * fps;
  if (f <= 0) return samples[0];
  if (f >= samples.length - 1) return samples[samples.length - 1];
  const i = Math.floor(f);
  return samples[i] + (samples[i + 1] - samples[i]) * (f - i);
}

/** 0 = black intro background, 1 = final light background. Scaled so the measured span maps onto config. */
export function bgProgress(t: number): number {
  const scaled = BG_START + ((t - T.bgFadeStart) * ((BG_SAMPLES.length - 1) / 30)) / T.bgFadeDuration;
  return lut(BG_SAMPLES, BG_START, 30, scaled) / 239;
}

/** Interface opacity: exponential ease-out measured on the "Book now" pill (time constant ~0.2 s). */
export function uiProgress(t: number): number {
  const x = t - T.uiFadeStart;
  if (x <= 0) return 0;
  if (x >= T.uiFadeDuration) return 1;
  // Normalised so it reaches exactly 1 at the end of the window.
  return (1 - Math.exp(-x / 0.2)) / (1 - Math.exp(-T.uiFadeDuration / 0.2));
}

/** Count-up progress of the stats table (ease-out quad over 1.3 s; matches 39/120 at +0.24 s and 100/120 at +0.74 s). */
export function countProgress(t: number): number {
  return easeOutQuad(clamp01((t - T.uiFadeStart) / T.countUpDuration));
}

/** Grain -> crisp type. */
export function solidProgress(t: number): number {
  return smoothstep(T.solidifyStart, T.solidifyEnd, t);
}

/** End of everything the intro animates. */
export const INTRO_END = T.uiFadeStart + Math.max(T.uiFadeDuration, T.countUpDuration);
