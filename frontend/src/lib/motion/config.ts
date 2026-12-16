/**
 * Landing motion, in one place. The CSS side (the same easings and the --motion switch) lives in
 * src/app/globals.css under "Motion"; keep the two in step. Set `enabled` to false to turn every JS effect off
 * (for a viva demo, say); prefers-reduced-motion and `--motion: 0` turn them off too.
 */
export const MOTION = {
  enabled: true,
  /** globals.css --ease-out-expo / --ease-out-quart. */
  easeOutExpo: "cubic-bezier(0.16, 1, 0.3, 1)",
  easeOutQuart: "cubic-bezier(0.25, 1, 0.5, 1)",
  /** Masked line reveal on section headlines: each line slides up out of its own mask. */
  lineReveal: {
    duration: 1100,
    /** Delay between lines, ms. */
    stagger: 90,
    /** Fraction of the element that must be in view before it plays. */
    threshold: 0.35,
  },
} as const;

/** False when the user asked for reduced motion, when --motion is 0, or when MOTION.enabled is off. */
export function motionAllowed(): boolean {
  if (!MOTION.enabled || typeof window === "undefined") return false;
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return false;
  const v = getComputedStyle(document.documentElement).getPropertyValue("--motion").trim();
  return v === "" || Number(v) !== 0;
}
