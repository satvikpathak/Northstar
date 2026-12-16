/**
 * Landing-page particle engine.
 *
 * Lifecycle:
 *   1. Intro: particles leave seven screen-edge streams, travel along them, then spring into the wordmark's pixels.
 *      The grain solidifies into crisp type, and the caller fades the page from black to light (onFrame hook).
 *   2. Rest: the wordmark is one crisp quad. The cursor acts as a brush: grains under it are pushed out and swirl,
 *      then spring back home. When nothing moves the engine sleeps (no simulation, no draw calls).
 *   3. Dock: on scroll the word turns to grains that fly, keeping the letter shapes, into the small top-left logo, which
 *      stays drawn in grains; the DOM logo under it stays as the (transparent) link. Scrolling back to the top
 *      reverses the flight.
 *
 * The simulation runs on the CPU in typed arrays (one tight loop, no allocations per frame) and the GPU only
 * draws. It advances in fixed steps (config.sim.step) whatever the display rate, and each frame is drawn
 * blended between the last two steps, so motion is identical and smooth at 60, 120 or 144 Hz. The intro clock
 * starts only after a few steady warm-up frames, so shader compilation and text sampling never cause a hitch. That keeps the code easy to follow and change, and is well inside budget: ~110k particles update in a
 * few milliseconds on a laptop, and the engine idles at zero cost once the wordmark settles.
 *
 * Resize-safe (debounced re-sample), DPR-aware, pauses while the tab is hidden, and `destroy()` removes every
 * listener and frees the GL context.
 */
import { PARTICLE_CONFIG as C } from "./config";
import { createNoise2D, mulberry32 } from "./noise";
import { createFixedStepper } from "./clock";
import { buildTrail, createState, emptyBrush, MODE, stepFree, stepParticle, type PointerSample, type ParticleState } from "./physics";
import { Renderer } from "./renderer";
import { boundsOf, rasterizeText, sampleTargets, type Box, type TextRaster } from "./sampler";
import { buildStreams, type Stream } from "./streams";
import { INTRO_END, smoothstep, solidProgress } from "./timeline";

export interface EngineOptions {
  canvas: HTMLCanvasElement;
  /** The wordmark element: one block child per line. */
  wordmark: HTMLElement;
  /** The small logo the wordmark docks into. Same structure. */
  logo: HTMLElement;
  /** Play the intro (false = start settled). */
  intro: boolean;
  /** Called every frame while the intro runs, with intro time in seconds, and once with INTRO_END when it ends. */
  onFrame?: (t: number) => void;
  /** Called when every particle has reached the logo (true) or left it (false). */
  onDocked?: (docked: boolean) => void;
  /** Called once if the GPU context is lost (e.g. a phone reclaims it); the engine has stopped by then. */
  onLost?: () => void;
}

export interface ParticleEngine {
  setColor(rgb: [number, number, number]): void;
  /** Dock into the logo (or come back). `instant` lands at once, for jumps to a section. */
  setDocked(docked: boolean, instant?: boolean): void;
  skipIntro(): void;
  readonly introDone: boolean;
  destroy(): void;
}

function deviceProfile() {
  const coarse = window.matchMedia("(pointer: coarse)").matches;
  const cores = navigator.hardwareConcurrency || 4;
  const budget = coarse ? C.budget.mobile : cores <= 4 ? C.budget.low : C.budget.desktop;
  const dpr = Math.min(window.devicePixelRatio || 1, coarse ? C.maxDpr.mobile : C.maxDpr.desktop);
  return { budget, dpr };
}

/** Stream index marking a late "spike" grain instead of a tendril grain. */
const SPIKE = 255;

export function createParticleEngine(opts: EngineOptions): ParticleEngine {
  const renderer = new Renderer(opts.canvas);
  const noise = createNoise2D(11);
  const profile = deviceProfile();
  let quality = 1; // grain budget multiplier (adaptive quality)
  let dprCap = Infinity; // canvas DPR cap (adaptive quality)
  let slowFrames = 0;
  let downgrades = 0;
  // Latency probe for tests (window.__tessaMeasureLatency = true): time from a pointer event over the letters to the
  // end of the first frame in which grains under it have moved; recorded as "tessa:pointer-to-frame" measures.
  let probe: { x: number; y: number; t: number } | null = null;

  let viewW = window.innerWidth;
  let viewH = window.innerHeight;
  let dpr = profile.dpr;
  let s: ParticleState = createState(0);
  let points = new Float32Array(0); // last simulated step: x, y, alpha per particle
  let prevPoints = new Float32Array(0); // the step before, for blending
  let drawPoints = new Float32Array(0); // what the GPU gets this frame
  let mask = new Uint8Array(0);
  let streams: Stream[] = [];
  let word: Box = { left: 0, top: 0, right: 0, bottom: 0 };
  let logoBox: Box = { left: 0, top: 0, right: 0, bottom: 0 };
  let color: [number, number, number] = [1, 1, 1];
  let scale = 1; // viewport scale vs the reference frame

  let t = opts.intro ? 0 : INTRO_END; // intro clock (s), only advances while visible
  let introDone = !opts.intro;
  let docked = false; // requested state
  let dockedReached = false;
  let flightT = 0; // seconds since the last dock/undock request
  let flown = false; // a dock or undock has happened since load
  let keepFrac = 1; // share of grains that stay visible in the small logo
  const FLIGHT = C.dock.travel + C.dock.stagger[1]; // seconds until the last grain has landed
  let raf = 0;
  /** One-shot redraw while sleeping (theme change). Separate from raf so wake() always starts the frame loop. */
  let drawRaf = 0;
  let last = 0;
  let sleeping = false;
  let destroyed = false;
  const bornAt = performance.now();
  let needsDraw = true;

  const brush = emptyBrush();
  /** Recent pointer positions (seconds on the performance clock); the brush is built from them every frame. */
  const samples: PointerSample[] = [];
  let pointerInside = false;
  let warmFrames = 0; // steady frames seen before the intro clock starts
  let started = !opts.intro;
  const stepper = createFixedStepper(C.sim.step, C.sim.maxSteps, (h) => simulate(h));

  function build(initial: boolean) {
    viewW = window.innerWidth;
    viewH = window.innerHeight;
    dpr = Math.min(deviceProfile().dpr, dprCap);
    renderer.resize(viewW, viewH, dpr);
    scale = Math.hypot(viewW, viewH) / Math.hypot(C.ref.width, C.ref.height);

    const raster: TextRaster = rasterizeText(opts.wordmark, dpr);
    const targets = sampleTargets(raster, Math.round(profile.budget * quality));
    const logoRaster = rasterizeText(opts.logo, dpr);
    const logoTargets = sampleTargets(logoRaster, 8000);
    word = boundsOf(targets);
    logoBox = boundsOf(logoTargets);
    // The logo is the same two lines, smaller: each grain's logo home is its own home scaled about the ink box, so
    // the grains keep the letter shapes the whole way. Keep about logoDensity grains per device pixel there.
    const k = (logoBox.bottom - logoBox.top) / Math.max(1, word.bottom - word.top);
    keepFrac = Math.min(1, C.dock.logoDensity * (targets.stride * k * dpr) ** 2);
    renderer.setText(raster, targets.gridW, targets.gridH, targets.stride);

    const n = targets.count;
    s = createState(n);
    points = new Float32Array(n * 3);
    prevPoints = new Float32Array(n * 3);
    drawPoints = new Float32Array(n * 3);
    mask = new Uint8Array(targets.gridW * targets.gridH);
    renderer.setCount(n);
    streams = buildStreams(viewW, viewH, C.ref.width, C.ref.height, word, 1.5, C.streams.leaveMargin);

    const rand = mulberry32(1234);
    const [gaMin, gaMax] = C.grain.alpha;
    for (let i = 0; i < n; i++) {
      s.tx[i] = targets.x[i];
      s.ty[i] = targets.y[i];
      s.cov[i] = targets.cov[i];
      s.cell[i] = targets.cell[i];
      s.seed[i] = rand();
      s.galpha[i] = gaMin + (gaMax - gaMin) * rand();
      const kk = (logoBox.bottom - logoBox.top) / Math.max(1, word.bottom - word.top);
      s.lx[i] = logoBox.left + (s.tx[i] - word.left) * kk;
      s.ly[i] = logoBox.top + (s.ty[i] - word.top) * kk;

      // Intro stream: the one whose end is nearest, with noise so the regions blend.
      let best = 0;
      let bestD = Infinity;
      for (let k = 0; k < streams.length; k++) {
        const d = Math.hypot(streams[k].endX - s.tx[i], streams[k].endY - s.ty[i]) * (0.55 + 0.9 * rand());
        if (d < bestD) {
          bestD = d;
          best = k;
        }
      }
      s.stream[i] = best;
      const rank = Math.pow(rand(), 1 / C.streams.ramp); // 0 = first out of the edge (the head), 1 = the tail
      s.launch[i] = C.timeline.streamsStart + best * C.streams.stagger + rank * C.streams.emitWindow;
      const base = Math.max(C.streams.speed * scale, streams[best].length / C.streams.maxTravel);
      // The head frays: early grains spread out along the path (speed scatter), sideways, and are fainter.
      const lead = (1 - rank) * (1 - rank);
      // Later grains flow faster, so the tendrils stay attached to the edges until ~2.3 s and still drain by ~3.2 s.
      s.speed[i] = base * (1 + C.streams.speedAccel * rank) * (1 + (rand() * 2 - 1) * (C.streams.speedJitter + C.streams.headScatter * lead));
      // Triangular distribution: dense core, frayed edges.
      s.lat[i] = (rand() + rand() - 1) * (1 + C.streams.headFray * lead);
      s.galpha[i] *= 1 - C.streams.headFade * lead;
      // A few late grains settle in from outside along short radial spikes (reference 2.8-3.4 s).
      if (rand() < C.streams.spikeShare) {
        s.stream[i] = SPIKE;
        s.launch[i] = C.streams.spikeStart + rand() * C.streams.spikeWindow;
      }
    }

    const playIntro = initial && opts.intro && !introDone;
    const inFlight = flown && flightT < FLIGHT;
    for (let i = 0; i < n; i++) {
      if (playIntro) {
        s.mode[i] = MODE.WAIT;
        s.px[i] = -9999;
        s.py[i] = -9999;
      } else if (inFlight) {
        // A resize mid-flight keeps the flight going (positions follow flightT).
        s.mode[i] = docked ? MODE.DOCK : MODE.UNDOCK;
        s.px[i] = s.tx[i];
        s.py[i] = s.ty[i];
      } else if (docked) {
        s.mode[i] = MODE.DOCKED;
        s.px[i] = s.lx[i];
        s.py[i] = s.ly[i];
      } else {
        s.mode[i] = MODE.FREE;
        s.px[i] = s.tx[i];
        s.py[i] = s.ty[i];
      }
    }
    if (!playIntro) {
      if (!introDone) finishIntro();
      if (docked && !inFlight) {
        dockedReached = true;
        opts.onDocked?.(true);
      }
    }
    // Relative to the letters, like the reference (not to the viewport).
    brush.radius = Math.min(C.cursor.maxRadius, Math.max(C.cursor.minRadius, (word.bottom - word.top) * C.cursor.radius));
    brush.push = C.cursor.push * scale;
    brush.swirl = C.cursor.swirl * scale;
    brush.drag = C.cursor.drag;
    brush.edgeNoise = C.cursor.edgeNoise;
    needsDraw = true;
  }

  function finishIntro() {
    if (!introDone) performance.mark("tessa:intro-end", { detail: { introTime: t } });
    introDone = true;
    t = Math.max(t, INTRO_END);
    opts.onFrame?.(INTRO_END);
  }

  function startFlight(toLogo: boolean, instant = false) {
    // The word flies as grains: each one from its home in the big word to the same spot in the small logo, with its
    // own small delay, a slight bow and a wobble mid-flight, so it reads as dust that keeps the letter shapes.
    // Reversing mid-flight continues from where every grain is (the timing is mirrored); an instant dock lands at once.
    flightT = instant ? FLIGHT : flown && flightT < FLIGHT ? FLIGHT - flightT : 0;
    flown = true;
    dockedReached = false;
    for (let i = 0; i < s.n; i++) {
      s.vx[i] = 0;
      s.vy[i] = 0;
      s.mode[i] = toLogo ? MODE.DOCK : MODE.UNDOCK;
    }
    wake();
  }

  /** Eased flight progress of grain i toward the logo (0 = big word, 1 = logo) at flight time ft. */
  function grainProgress(i: number, ft: number): number {
    const [d0, d1] = C.dock.stagger;
    const across = (s.tx[i] - word.left) / Math.max(1, word.right - word.left);
    const delay = d0 + (d1 - d0) * (0.8 * across + 0.2 * ((s.seed[i] * 5.31) % 1));
    const u = Math.min(1, Math.max(0, (ft - delay) / C.dock.travel));
    // Ease out: the grains leave at once (the scroll already happened) and land softly.
    return 1 - (1 - u) * (1 - u) * (1 - u);
  }

  /** 0 = the big wordmark, 1 = the small logo; overall progress of the current dock or undock (grain size). */
  function dockProgress(): number {
    if (!flown) return 0;
    const u = Math.min(1, flightT / FLIGHT);
    const e = u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2;
    return docked ? e : 1 - e;
  }

  /** Advance the simulation one frame and fill the GPU buffers. */
  function simulate(dt: number) {
    const clockDt = dt;
    if (!introDone) {
      t += clockDt;
      if (t >= INTRO_END) finishIntro();
    }
    flightT += clockDt;
    const S = introDone ? 1 : solidProgress(t);
    const springP = { ...(t < C.timeline.solidifyEnd ? C.physics.intro : C.physics.rest), maxSpeed: C.physics.maxSpeed, wander: C.physics.wander };
    const b = brush; // rebuilt once per frame in frame()
    const widthEdge = C.streams.widthEdge * scale;
    const widthEnd = C.streams.widthEnd * scale;

    let parked = 0;
    let settled = 0;
    prevPoints.set(points);
    mask.fill(0);

    for (let i = 0; i < s.n; i++) {
      let mode = s.mode[i];
      let alpha = 0;
      const o = i * 3;

      if (mode === MODE.WAIT) {
        if (t < s.launch[i]) {
          points[o + 2] = 0;
          continue;
        }
        if (s.stream[i] === SPIKE) {
          // Start outside the letters on one of a few radial spikes and spring home from there.
          const cxw = (word.left + word.right) / 2;
          const cyw = (word.top + word.bottom) / 2;
          const spikes = C.streams.spikes;
          const a0 = Math.atan2(s.ty[i] - cyw, s.tx[i] - cxw);
          const a = Math.round((a0 / (2 * Math.PI)) * spikes) * ((2 * Math.PI) / spikes) + 0.35 + (s.seed[i] - 0.5) * 0.05;
          const d = (C.streams.spikeLength[0] + (C.streams.spikeLength[1] - C.streams.spikeLength[0]) * s.seed[i]) * scale;
          // Every grain of a spike starts on one thin line that leaves the block's edge in that direction.
          const dx = Math.cos(a);
          const dy = Math.sin(a);
          const hw = (word.right - word.left) / 2;
          const hh = (word.bottom - word.top) / 2;
          const edge = Math.min(Math.abs(dx) > 1e-3 ? hw / Math.abs(dx) : Infinity, Math.abs(dy) > 1e-3 ? hh / Math.abs(dy) : Infinity);
          const side = (((i * 7919) % 1000) / 1000 - 0.5) * 6 * scale;
          s.px[i] = cxw + dx * (edge + d) - dy * side;
          s.py[i] = cyw + dy * (edge + d) + dx * side;
          s.vx[i] = 0;
          s.vy[i] = 0;
          mode = s.mode[i] = MODE.FREE;
        } else mode = s.mode[i] = MODE.PATH;
      }

      if (mode === MODE.PATH) {
        const st = streams[s.stream[i]];
        const arc = (t - s.launch[i]) * s.speed[i];
        const u = arc / st.length;
        // Continuous position along the resampled path (blend the two nearest samples, no 1.5 px steps).
        const last = st.pts.length / 2 - 1;
        const fk = Math.min(last, arc / st.step);
        const k = Math.min(last - 1, Math.floor(fk));
        const f = fk - k;
        const wdt = widthEdge + (widthEnd - widthEdge) * Math.pow(Math.min(1, u), C.streams.widthPower);
        const wob = Math.sin(s.seed[i] * 43.7 + t * 2.3) * 0.22;
        const lat = (s.lat[i] + wob) * wdt;
        const cx = st.pts[k * 2] + (st.pts[k * 2 + 2] - st.pts[k * 2]) * f;
        const cy = st.pts[k * 2 + 1] + (st.pts[k * 2 + 3] - st.pts[k * 2 + 1]) * f;
        const x = cx + st.nrm[k * 2] * lat;
        const y = cy + st.nrm[k * 2 + 1] * lat;
        s.px[i] = x;
        s.py[i] = y;
        // Each grain leaves the tendril once it reaches the letter block (some a little deeper) and springs to its own
        // pixel from there, so the tendrils stay thin up to the letters and the letters fill as dots, not a haze.
        const leave = st.enter + (st.length - st.enter) * C.streams.leaveDepth * ((s.seed[i] * 7.31) % 1);
        if (u >= 1 || arc >= leave) {
          s.mode[i] = MODE.FREE;
          s.vx[i] = st.tan[k * 2] * s.speed[i] * C.physics.handoff;
          s.vy[i] = st.tan[k * 2 + 1] * s.speed[i] * C.physics.handoff;
        }
        points[o] = x;
        points[o + 1] = y;
        points[o + 2] = s.galpha[i];
        continue;
      }

      if (mode === MODE.DOCK || mode === MODE.UNDOCK || mode === MODE.DOCKED) {
        // Grains carry the word; the crisp quad stays hidden (mask 0) until they are home again.
        const keep = (s.seed[i] * 13.73) % 1 < keepFrac;
        if (mode === MODE.DOCKED) {
          points[o] = s.lx[i];
          points[o + 1] = s.ly[i];
          points[o + 2] = keep ? s.galpha[i] : 0;
          parked++;
          continue;
        }
        // Undock plays the dock backwards (starts in the logo, ends at home); a reversal mid-flight is continuous
        // because startFlight mirrors the clock.
        const e = mode === MODE.DOCK ? grainProgress(i, flightT) : grainProgress(i, FLIGHT - flightT);
        const hx = s.tx[i];
        const hy = s.ty[i];
        const dx = s.lx[i] - hx;
        const dy = s.ly[i] - hy;
        const arc = Math.sin(Math.PI * e);
        const wob = C.dock.curl * scale * arc;
        const ph = s.seed[i] * 40;
        // Bow: perpendicular to the path (always to the same side), plus a small curl-like wobble.
        points[o] = hx + dx * e + dy * C.dock.bow * arc + wob * Math.sin(ph + e * 7);
        points[o + 1] = hy + dy * e - dx * C.dock.bow * arc + wob * Math.cos(ph * 0.77 + e * 6);
        points[o + 2] = keep ? s.galpha[i] : s.galpha[i] * (1 - e) * (1 - e);
        s.px[i] = points[o];
        s.py[i] = points[o + 1];
        if (flightT >= FLIGHT) {
          if (mode === MODE.DOCK) {
            s.mode[i] = MODE.DOCKED;
            parked++;
          } else {
            s.mode[i] = MODE.FREE;
            s.px[i] = hx;
            s.py[i] = hy;
          }
        }
        continue;
      }

      // FREE / REST: physics. After the intro, particles that are home and still rest and cost nothing.
      const d = introDone ? stepParticle(s, i, dt, springP, b, noise, t, C.settle) : stepFree(s, i, dt, springP, b, noise, t);
      if (s.mode[i] === MODE.REST) {
        mask[s.cell[i]] = 255;
        points[o] = s.px[i];
        points[o + 1] = s.py[i];
        points[o + 2] = 0;
        settled++;
        continue;
      }
      const home = S * (1 - smoothstep(C.settle.distance, 2, d));
      mask[s.cell[i]] = Math.round(home * 255);
      alpha = s.galpha[i] * (1 - home);
      if (S < 1) alpha = Math.max(alpha, s.galpha[i] * 0.85 * (1 - S));
      points[o] = s.px[i];
      points[o + 1] = s.py[i];
      points[o + 2] = alpha;
    }

    // Every grain has landed in the logo: tell the page (the text logo stays as the accessible link, drawn by grains).
    if (docked && parked === s.n && !dockedReached) {
      dockedReached = true;
      opts.onDocked?.(true);
    }

    // Sleep when every particle rests exactly home and the brush is not pushing (a resting cursor never pushes).
    if (introDone && !docked && settled === s.n && !brush.active) {
      prevPoints.set(points);
      sleeping = true;
    }
    if (introDone && docked && dockedReached) {
      prevPoints.set(points);
      sleeping = true;
    }
  }

  function draw(blend = 1) {
    // Draw between the last two fixed steps. A grain that just appeared (alpha was 0) is drawn where it is now.
    const n3 = points.length;
    for (let o = 0; o < n3; o += 3) {
      const a0 = prevPoints[o + 2];
      if (a0 === 0 || blend >= 1) {
        drawPoints[o] = points[o];
        drawPoints[o + 1] = points[o + 1];
      } else {
        drawPoints[o] = prevPoints[o] + (points[o] - prevPoints[o]) * blend;
        drawPoints[o + 1] = prevPoints[o + 1] + (points[o + 1] - prevPoints[o + 1]) * blend;
      }
      drawPoints[o + 2] = points[o + 2];
    }
    renderer.upload(drawPoints, mask);
    render();
  }

  const grainSizeBase = () => C.grain.size * Math.max(1, scale);
  function render() {
    const grainSize = Math.max(C.dock.logoGrain / dpr, grainSizeBase());
    renderer.draw({
      viewW,
      viewH,
      dpr,
      // Grains shrink to ~1 device px on the way into the small logo.
      grainSize: grainSize + (C.dock.logoGrain / dpr - grainSize) * dockProgress(),
      color,
      quadOpacity: 1,
      pointOpacity: 1,
    });
    needsDraw = false;
  }


  function frame(now: number) {
    raf = 0;
    if (destroyed) return;
    const elapsed = Math.max(0, (now - last) / 1000);
    last = now;
    if (!started) {
      // Warm-up: the first frames pay for shader compilation and uploads. Draw (nothing visible yet) until two
      // frames in a row arrive on time, then start the intro clock, so t = 0 is always followed by smooth frames.
      draw();
      warmFrames = elapsed > 0 && elapsed < C.sim.warmFrameMax ? warmFrames + 1 : 0;
      if (warmFrames >= 2 || now - bornAt > 600) {
        started = true;
        performance.mark("tessa:intro-start");
      }
      raf = requestAnimationFrame(frame);
      return;
    }
    // Real elapsed time drives the fixed-step clock. Only a long stall (hidden tab, debugger) is cut short.
    const work0 = performance.now();
    updateBrush(work0 / 1000);
    const blend = stepper.advance(Math.min(elapsed, C.sim.maxElapsed));
    if (!introDone) opts.onFrame?.(t);
    // While the brush pushes, draw the newest step (no blend back toward the previous one): the grains answer the
    // pointer on this frame instead of up to one step later.
    draw(brush.active ? 1 : blend);
    if (probe) checkProbe();
    adapt(performance.now() - work0);
    if (!sleeping) raf = requestAnimationFrame(frame);
  }

  /** Fewer grains and a lower canvas DPR when the engine's own work per frame is too slow for too long. */
  function adapt(workMs: number) {
    const A = C.adapt;
    if (!introDone || docked || flightT < FLIGHT || downgrades >= A.steps) return;
    slowFrames = workMs > A.budgetMs ? slowFrames + 1 : 0;
    if (slowFrames < A.frames) return;
    slowFrames = 0;
    downgrades++;
    quality *= A.scale;
    dprCap = Math.min(dprCap, A.dpr);
    build(false);
    wake();
  }

  function checkProbe() {
    const p = probe;
    if (!p) return;
    const r2 = (brush.radius * 0.8) ** 2;
    for (let i = 0; i < s.n; i++) {
      const dx = s.tx[i] - p.x;
      const dy = s.ty[i] - p.y;
      if (dx * dx + dy * dy > r2) continue;
      if (Math.abs(s.px[i] - s.tx[i]) + Math.abs(s.py[i] - s.ty[i]) > 2) {
        performance.measure("tessa:pointer-to-frame", { start: p.t, end: performance.now() });
        probe = null;
        return;
      }
    }
  }

  function brushReady() {
    return introDone || t >= C.timeline.solidifyEnd;
  }

  /** Rebuild the brush from recent pointer samples; a cursor that has stopped pushes nothing. */
  function updateBrush(nowSec: number) {
    // The brush works as soon as the letters are solid (reference: the visitor brushes from ~5.5 s, before the UI is in).
    const on = pointerInside && brushReady() && !docked;
    while (samples.length > 2 && nowSec - samples[1].t > C.cursor.trail.life) samples.shift();
    if (!on || !buildTrail(brush, samples, nowSec, C.cursor.trail)) brush.active = false;
  }

  function wake() {
    if (destroyed || document.hidden) return;
    sleeping = false;
    if (!raf) {
      last = performance.now();
      stepper.reset();
      raf = requestAnimationFrame(frame);
    }
  }

  function requestDraw() {
    needsDraw = true;
    if (sleeping && !raf && !drawRaf && !destroyed) {
      drawRaf = requestAnimationFrame(() => {
        drawRaf = 0;
        if (needsDraw && !raf) draw();
      });
    }
  }

  // --- input ---------------------------------------------------------------------------------------------
  function onPointerMove(e: PointerEvent) {
    pointerInside = true;
    // Every hardware sample since the last event (pointerrawupdate / coalesced events), each with its own time stamp,
    // so the brush follows the real path at the mouse's rate, not one point per frame.
    const list = typeof e.getCoalescedEvents === "function" ? e.getCoalescedEvents() : [];
    for (const ev of list.length ? list : [e]) samples.push({ x: ev.clientX, y: ev.clientY, t: (ev.timeStamp || performance.now()) / 1000 });
    while (samples.length > 48) samples.shift();
    const w = window as unknown as { __tessaMeasureLatency?: boolean };
    if (w.__tessaMeasureLatency && !probe && e.clientX > word.left && e.clientX < word.right && e.clientY > word.top && e.clientY < word.bottom)
      probe = { x: e.clientX, y: e.clientY, t: e.timeStamp || performance.now() };
    if (!brushReady() || docked) return;
    // Wake only when the stroke can reach the wordmark (rim plus stretch around the block).
    const reach = brush.radius * 2.5;
    if (e.clientX > word.left - reach && e.clientX < word.right + reach && e.clientY > word.top - reach && e.clientY < word.bottom + reach) wake();
  }
  function onPointerLeave() {
    pointerInside = false;
    samples.length = 0;
  }
  function onPointerUp(e: PointerEvent) {
    // A finger lifted from the screen is no longer a brush; a mouse keeps hovering.
    if (e.pointerType !== "mouse") onPointerLeave();
  }

  let resizeTimer = 0;
  function onResize() {
    window.clearTimeout(resizeTimer);
    resizeTimer = window.setTimeout(() => {
      if (destroyed) return;
      if (window.innerWidth === viewW && window.innerHeight === viewH && Math.min(deviceProfile().dpr, dprCap) === dpr) return;
      build(false);
      wake();
    }, 180);
  }

  function onVisibility() {
    if (document.hidden) {
      if (raf) cancelAnimationFrame(raf);
      raf = 0;
    } else if (!sleeping) {
      wake();
    } else {
      requestDraw();
    }
  }

  // pointerrawupdate fires as soon as the hardware reports (not aligned to the next frame); pointermove elsewhere.
  const moveEvent = "onpointerrawupdate" in window ? "pointerrawupdate" : "pointermove";
  window.addEventListener(moveEvent, onPointerMove as EventListener, { passive: true });
  window.addEventListener("pointerdown", onPointerMove, { passive: true });
  document.documentElement.addEventListener("pointerleave", onPointerLeave);
  window.addEventListener("pointerup", onPointerUp, { passive: true });
  window.addEventListener("pointercancel", onPointerUp, { passive: true });
  window.addEventListener("blur", onPointerLeave);
  window.addEventListener("resize", onResize);
  document.addEventListener("visibilitychange", onVisibility);

  function onContextLost(e: Event) {
    e.preventDefault();
    teardown();
    opts.onLost?.();
  }
  opts.canvas.addEventListener("webglcontextlost", onContextLost);

  /** Stop everything and release the GPU context; safe to call twice. */
  function teardown() {
    if (destroyed) return;
    destroyed = true;
    if (raf) cancelAnimationFrame(raf);
    if (drawRaf) cancelAnimationFrame(drawRaf);
    window.clearTimeout(resizeTimer);
    window.removeEventListener(moveEvent, onPointerMove as EventListener);
    window.removeEventListener("pointerdown", onPointerMove);
    document.documentElement.removeEventListener("pointerleave", onPointerLeave);
    window.removeEventListener("pointerup", onPointerUp);
    window.removeEventListener("pointercancel", onPointerUp);
    window.removeEventListener("blur", onPointerLeave);
    window.removeEventListener("resize", onResize);
    document.removeEventListener("visibilitychange", onVisibility);
    opts.canvas.removeEventListener("webglcontextlost", onContextLost);
    renderer.dispose();
  }

  try {
    build(true);
  } catch (err) {
    teardown(); // nothing may leak when the page falls back to the static wordmark
    throw err;
  }
  wake();

  return {
    setColor(rgb) {
      color = rgb;
      if (sleeping) requestDraw();
    },
    setDocked(next, instant = false) {
      if (next === docked) return;
      if (!introDone) skip();
      docked = next;
      if (!next && dockedReached) opts.onDocked?.(false);
      startFlight(next, instant);
    },
    skipIntro: skip,
    get introDone() {
      return introDone;
    },
    destroy() {
      teardown();
    },
  };

  function skip() {
    if (introDone) return;
    for (let i = 0; i < s.n; i++) {
      s.mode[i] = MODE.FREE;
      s.px[i] = s.tx[i];
      s.py[i] = s.ty[i];
      s.vx[i] = 0;
      s.vy[i] = 0;
    }
    finishIntro();
    wake();
  }
}
