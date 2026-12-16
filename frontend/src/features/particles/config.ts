/**
 * Every tunable number of the landing-page particle engine, in one place.
 *
 * Timings were measured frame by frame (30 fps) from the reference animation (see README credits):
 * a 10.2 s capture at 1242x720. Distances marked "ref px" are in that 1242x720 frame and are scaled to the
 * current viewport at run time, so the composition keeps the same proportions on any screen.
 *
 * Safe to edit live: change a value, save, and the dev server hot-reloads the landing page.
 */
export const PARTICLE_CONFIG = {
  /** Size of the reference frame the "ref px" numbers below were measured in. */
  ref: { width: 1242, height: 720 },

  /** Particle budget. One particle per sampled pixel cell of the wordmark; the sampling stride grows until the count fits. */
  budget: {
    desktop: 110_000,
    /** <= 4 logical cores. */
    low: 45_000,
    /** Coarse pointer (phones, tablets). */
    mobile: 26_000,
  },
  /** Device pixel ratio cap: higher DPR means more pixels to fill, not a better look for grain. */
  maxDpr: { desktop: 2, mobile: 1.5 },

  /** Adaptive quality: if the engine's own work per frame (simulate + draw) stays above `budgetMs` for `frames`
   *  frames in a row, it rebuilds with fewer grains (x `scale`) and the canvas capped at `dpr`. At most `steps` times. */
  adapt: { budgetMs: 12, frames: 30, scale: 0.6, dpr: 1.25, steps: 2 },

  /** Look of a loose grain (a particle away from its home pixel). */
  grain: {
    /** Grain size in CSS px at the reference width (scaled up with the viewport, never below 1 CSS px). The
     *  reference grains are about 1 px at 1242 px wide; variety comes from opacity, not size. */
    size: 1.3,
    /** Each grain gets a random opacity in this range, which gives the speckled fill. */
    alpha: [0.55, 1] as const,
  },

  /** The intro streams (the "tendrils" that pour into the wordmark). */
  streams: {
    /** Travel speed of the first grains along a path, ref px per second (heads reach the letters at ~1.4 s). */
    speed: 340,
    /** Later grains flow faster: speed x (1 + speedAccel x emission rank). Keeps the tendrils attached to the screen
     *  edges until ~2.3 s while the last grains are still in flight at 2.5-2.8 s and arrive by ~3.2 s. */
    speedAccel: 0.5,
    /** +- fraction of random speed variation per particle. */
    speedJitter: 0.08,
    /** Tendril half-width at the screen edge and at the wordmark end, ref px. The core stays thin (~4 px) for most
     *  of the length and only opens up near the letters (width grows with progress^widthPower). */
    widthEdge: 3.2,
    widthEnd: 14,
    widthPower: 2.5,
    /** Seconds over which each stream emits its particles. The tail leaves the edge when emission stops. */
    emitWindow: 2.15,
    /** Emission ramps up (launch = window * u^(1/ramp), density grows like t^(ramp-1)): sparse heads, dense bodies. */
    ramp: 1.5,
    /** Longest time any particle may spend on its path, s. Long streams speed up so every tail drains by ~3.2 s. */
    maxTravel: 1.5,
    /** Delay between stream starts, seconds. */
    stagger: 0.035,
    /** The first grains out of the edge fray a little: extra sideways spread (x the core width), speed scatter and
     *  fade. Kept small: the reference heads scatter only slightly, the centre stays mostly black. */
    headFray: 0.2,
    headScatter: 0.04,
    headFade: 0.5,
    /** Where a grain leaves its tendril for its own pixel: at the point the path first reaches the letter block
     *  (grown by leaveMargin ref px), plus up to leaveDepth of the rest of the path. The tendrils stay thin and
     *  bright up to the letters and the letters fill as sparse dots (reference 1.5-2.5 s), instead of a haze. */
    leaveMargin: 10,
    leaveDepth: 0.55,
    /** Late radial spikes around the letters: share of grains, start time and window (s), number of spike
     *  directions, and spike length range (ref px). The reference shows them at ~2.8-3.4 s. */
    spikeShare: 0.06,
    spikeStart: 2.55,
    spikeWindow: 0.45,
    spikes: 9,
    spikeLength: [40, 150] as const,
  },

  /** Spring that pulls every particle to its home pixel (semi-implicit Euler, per-second units). */
  physics: {
    /** While the intro pours in: stiff and a little under-damped, so arrivals fan out briefly, then land. */
    intro: { stiffness: 140, damping: 19 },
    /** After the intro: just under critical damping. Reference heal (post720.mp4): the cursor leaves the letters at
     *  ~6.43 s; 90% of the disturbance is gone by ~6.9 s and the letters are whole by ~7.05 s, so ~0.45 s / ~0.6 s. */
    rest: { stiffness: 110, damping: 20 },
    /** Fraction of the stream speed a particle keeps when it leaves its path and starts springing home. */
    handoff: 0.15,
    /** Velocity clamp, CSS px per second. */
    maxSpeed: 3200,
    /** Curl-noise wander added to displaced particles (px/s^2 at full displacement). */
    wander: 30,
  },

  /** A free particle this close to home (px) and this slow (px/s) snaps exactly home and rests. */
  settle: { distance: 0.5, speed: 4 },

  /** Simulation clock: fixed steps, independent of the display refresh rate. */
  sim: {
    /** Seconds per physics step (120 Hz). Frames are drawn blended between the last two steps. */
    step: 1 / 120,
    /** At most this many steps per frame (= maxElapsed), so even slow frames keep the intro on real time; only a
     *  stall longer than maxElapsed is dropped. */
    maxSteps: 30,
    /** Elapsed time per frame is capped here (hidden tab, debugger). */
    maxElapsed: 0.25,
    /** Warm-up: the intro starts after two consecutive frames shorter than this (s). */
    warmFrameMax: 0.025,
  },

  /** The cursor brush. */
  cursor: {
    /** Brush radius as a fraction of the wordmark's height (both lines), clamped in CSS px. Measured on the reference
     *  (post720.mp4, 6.0-7.5 s, 1242 px frame): the cleared channel is ~60-70 px wide on a 207 px tall word block,
     *  so the radius is ~35 px = 0.17 of the block. */
    radius: 0.17,
    minRadius: 14,
    maxRadius: 120,
    /** Outward push at the brush centre, px/s^2 (scaled with the viewport). Tuned so a 700 px/s stroke throws grains ~56 px
     *  (p99) and at most ~67 px; reference p95 ~55 px, max ~65-83 px. */
    push: 5000,
    /** Tangential swirl at the brush centre, px/s^2. */
    swirl: 2200,
    /** How strongly grains under the brush pick up the cursor's own velocity (per second). Low, so grains spray out
     *  sideways instead of being dragged far along the stroke. */
    drag: 0.3,
    /** Rim roughness: the hole's radius varies by +- this fraction with position, so it is never a circle. */
    edgeNoise: 0.5,
    /** The brush follows the cursor's recent path, not one point. */
    trail: {
      /** Seconds a pointer sample keeps pushing. Short, so the push stays under the cursor instead of trailing it. */
      life: 0.05,
      /** Below minSpeed (px/s) a cursor pushes nothing; at fullSpeed it pushes fully (an ordinary hand movement). */
      minSpeed: 20,
      fullSpeed: 600,
      /** Strength cap for fast flicks, x full. */
      maxWeight: 1.5,
      /** Extra stretch of the brush along the motion at full strength (1 = twice as long as wide). */
      stretch: 0.8,
    },
  },

  /** Wordmark -> small top-left logo transition on scroll. */
  dock: {
    /** Scroll distance (CSS px) that triggers the dock, and the one that releases it again. */
    enterAt: 24,
    leaveAt: 8,
    /** Each grain flies from its home in the big word to the same spot in the small logo (and back) in this many
     *  seconds, eased in and out. Reference (post720.mp4): the word leaves at ~8.0 s and the logo is whole by ~8.37 s. */
    travel: 0.38,
    /** Per-grain start delay, seconds. Mostly by position (the word peels off from its left edge) with a little
     *  randomness, so neighbouring grains travel together and the letters keep their shape: dust, not a smear. */
    stagger: [0.02, 0.06] as const,
    /** Sideways bow of each grain's path, as a fraction of its travel distance (the reference's curved sweep). */
    bow: 0.12,
    /** Curl-like wobble mid-flight, px at the reference width (zero at both ends). */
    curl: 6,
    /** Grains per device pixel of logo area; the rest fade out on the way, so the small logo keeps a grain texture
     *  instead of a solid blot. */
    logoDensity: 0.9,
    /** Grain size in device px once docked (the reference logo is ~1 px grains). */
    logoGrain: 1,
  },

  /**
   * Intro timeline in seconds from the first frame (measured at 30 fps from the reference).
   * 0.10 first grains at the edges; 1.4 heads reach the letters; 2.8 letters fully speckled;
   * 3.0-3.5 grain solidifies into crisp type; 4.03-4.93 background black -> #efefef while the type goes
   * #dcdcdc -> #121212; 4.93 the interface fades in (easing out over ~1 s) and the numbers count up for 1.3 s.
   */
  timeline: {
    streamsStart: 0.1,
    solidifyStart: 3.0,
    solidifyEnd: 3.5,
    bgFadeStart: 4.03,
    bgFadeDuration: 0.9,
    uiFadeStart: 4.93,
    uiFadeDuration: 1.0,
    countUpDuration: 1.3,
  },
} as const;

export type ParticleConfig = typeof PARTICLE_CONFIG;
