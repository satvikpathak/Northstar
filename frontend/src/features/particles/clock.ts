/**
 * Fixed-step simulation clock. The display refresh rate (60, 120, 144 Hz or an uneven mix) only decides how many
 * fixed steps run per frame and how far between the last two steps the frame is drawn; the simulation itself always
 * advances in identical steps of `step` seconds, so particle positions at a given time do not depend on the display.
 */
export interface FixedStepper {
  /** Feed real elapsed seconds; runs whole steps and returns the draw blend 0..1 between the previous and last step. */
  advance(elapsed: number): number;
  /** Steps run so far. */
  readonly steps: number;
  reset(): void;
}

export function createFixedStepper(step: number, maxSteps: number, run: (h: number) => void): FixedStepper {
  let acc = 0;
  let steps = 0;
  return {
    advance(elapsed) {
      acc += Math.max(0, elapsed);
      let n = 0;
      // A tiny epsilon keeps 1/60 + 1/60 + ... from landing a hair under a step boundary because of rounding.
      while (acc >= step - 1e-9 && n < maxSteps) {
        run(step);
        acc -= step;
        n++;
        steps++;
      }
      // After a long stall drop the backlog instead of fast-forwarding (no spiral of death).
      if (acc >= step) acc = acc % step;
      return Math.min(1, Math.max(0, acc / step));
    },
    get steps() {
      return steps;
    },
    reset() {
      acc = 0;
    },
  };
}
