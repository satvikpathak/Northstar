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

  /** Look of a loose grain (a particle away from its home pixel). */
  grain: {
    /** Grain size in CSS px at the reference width (scaled up with the viewport, never below 1 CSS px). The
     *  reference grains are about 1 px at 1242 px wide; variety comes from opacity, not size. */
    size: 1.3,
    /** Each grain gets a random opacity in this range, which gives the speckled fill. */
    alpha: [0.55, 1] as const,
  },

  /** Grain on the letters at rest: a sparse speckle of lighter pixels that re-rolls a few times a second, so the
   *  solid word keeps the reference's printed, slightly alive texture. Drawn by the GPU only, no simulation. */
  shimmer: {
    /** Share of letter pixels that are a speck at any moment. */
    density: 0.03,
    /** How much a speck lightens its pixel (0..1). */
    strength: 0.5,
    /** Re-rolls per second (the redraw rate while the engine otherwise sleeps). */
    fps: 10,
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
    /** After the intro: just under critical damping. A fast stroke (grains thrown ~140 px) heals in 1.22 s (unit test); the reference
     *  takes ~1.0-1.1 s (cursor leaves the letters at 6.33 s, whole again by ~7.4 s, frames 190-224). */
    rest: { stiffness: 52, damping: 14 },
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
    /** Brush radius as a fraction of viewport width (reference hole: ~35 px of 1242), clamped in CSS px. */
    radius: 0.055,
    minRadius: 40,
    maxRadius: 120,
    /** Outward push at the brush centre, px/s^2. Strong enough to clear a hole and pile grains on the rim. */
    push: 9000,
    /** Tangential swirl at the brush centre, px/s^2. */
    swirl: 1400,
    /** How strongly grains under the brush pick up the cursor's own velocity (per second). */
    drag: 1.1,
    /** Rim roughness: the hole's radius varies by +- this fraction with position, so it is never a circle. */
    edgeNoise: 0.45,
    /** The brush follows the cursor's recent path, not one point. */
    trail: {
      /** Seconds a pointer sample keeps pushing. */
      life: 0.09,
      /** Below minSpeed (px/s) a cursor pushes nothing; at fullSpeed it pushes fully. */
      minSpeed: 40,
      fullSpeed: 900,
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
    /** Flight time of one particle, seconds. With stagger and drain the whole move takes ~0.48 s (reference 8.0-8.45 s). */
    duration: 0.28,
    /** Left-to-right dissolve across the block, seconds. */
    stagger: 0.14,
    /** Random extra delay per particle, seconds. It sets how long each ribbon looks in flight. */
    drain: 0.06,
    /** Number of ribbons the particles group into while flying. */
    bundles: 4,
    /** Ribbon half-width mid-flight, ref px. */
    width: 3,
    /** Spacing between neighbouring ribbons at their widest, ref px. */
    spread: 30,
    /** Flying grains closer than this (ref px) above the top of the page content are hidden (see setClip). */
    clipMargin: 16,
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
