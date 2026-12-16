/**
 * Landing-page particle engine.
 *
 * Lifecycle:
 *   1. Intro: particles leave seven screen-edge streams, travel along them, then spring into the wordmark's pixels.
 *      The grain solidifies into crisp type, and the caller fades the page from black to light (onFrame hook).
 *   2. Rest: the wordmark is one crisp quad. The cursor acts as a brush: grains under it are pushed out and swirl,
 *      then spring back home. When nothing moves the engine sleeps (no simulation, no draw calls).
 *   3. Dock: on scroll the particles fly in ribbons to the small top-left logo; the caller then shows the DOM logo.
 *
 * The simulation runs on the CPU in typed arrays (one tight loop, no allocations per frame) and the GPU only
 * draws. That keeps the code easy to follow and change, and is well inside budget: ~110k particles update in a
 * few milliseconds on a laptop, and the engine idles at zero cost once the wordmark settles.
 *
 * Resize-safe (debounced re-sample), DPR-aware, pauses while the tab is hidden, and `destroy()` removes every
 * listener and frees the GL context.
 */
import { PARTICLE_CONFIG as C } from "./config";
import { createNoise2D, mulberry32 } from "./noise";
import { createState, MODE, stepFree, type Brush, type ParticleState } from "./physics";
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
}

export interface ParticleEngine {
  setColor(rgb: [number, number, number]): void;
  setDocked(docked: boolean): void;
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

/** Gentler than cubic at both ends, so letters start moving at once and ribbons stay thin mid-flight. */
function easeInOutQuad(u: number) {
  return u < 0.5 ? 2 * u * u : 1 - Math.pow(-2 * u + 2, 2) / 2;
}

export function createParticleEngine(opts: EngineOptions): ParticleEngine {
  const renderer = new Renderer(opts.canvas);
  const noise = createNoise2D(11);
  const profile = deviceProfile();

  let viewW = window.innerWidth;
  let viewH = window.innerHeight;
  let dpr = profile.dpr;
  let s: ParticleState = createState(0);
  let points = new Float32Array(0);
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
  let dockFade = 1; // grains opacity while parked on the logo
  let raf = 0;
  let last = 0;
  let sleeping = false;
  let destroyed = false;
  let needsDraw = true;

  const brush: Brush = { active: false, x: 0, y: 0, vx: 0, vy: 0, radius: 40, push: 0, swirl: 0, drag: 0 };
  let lastPointer = { x: 0, y: 0, time: 0 };

  function build(initial: boolean) {
    viewW = window.innerWidth;
    viewH = window.innerHeight;
    dpr = deviceProfile().dpr;
    renderer.resize(viewW, viewH, dpr);
    scale = Math.hypot(viewW, viewH) / Math.hypot(C.ref.width, C.ref.height);

    const raster: TextRaster = rasterizeText(opts.wordmark, dpr);
    const targets = sampleTargets(raster, profile.budget);
    const logoRaster = rasterizeText(opts.logo, dpr);
    const logoTargets = sampleTargets(logoRaster, 8000);
    word = boundsOf(targets);
    logoBox = boundsOf(logoTargets);
    renderer.setText(raster, targets.gridW, targets.gridH, targets.stride);

    const n = targets.count;
    s = createState(n);
    points = new Float32Array(n * 3);
    mask = new Uint8Array(targets.gridW * targets.gridH);
    renderer.setCount(n);
    streams = buildStreams(viewW, viewH, C.ref.width, C.ref.height, word);

    const rand = mulberry32(1234);
    const [gaMin, gaMax] = C.grain.alpha;
    for (let i = 0; i < n; i++) {
      s.tx[i] = targets.x[i];
      s.ty[i] = targets.y[i];
      s.cov[i] = targets.cov[i];
      s.cell[i] = targets.cell[i];
      s.seed[i] = rand();
      s.galpha[i] = gaMin + (gaMax - gaMin) * rand();
      const j = Math.floor(rand() * logoTargets.count);
      s.lx[i] = logoTargets.x[j] + (rand() - 0.5) * 0.6;
      s.ly[i] = logoTargets.y[j] + (rand() - 0.5) * 0.6;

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
      s.launch[i] = C.timeline.streamsStart + best * C.streams.stagger + Math.pow(rand(), 1 / C.streams.ramp) * C.streams.emitWindow;
      const base = Math.max(C.streams.speed * scale, streams[best].length / C.streams.maxTravel);
      s.speed[i] = base * (1 + (rand() * 2 - 1) * C.streams.speedJitter);
      // Triangular distribution: dense core, frayed edges.
      s.lat[i] = rand() + rand() - 1;
    }

    const playIntro = initial && opts.intro && !introDone;
    for (let i = 0; i < n; i++) {
      if (playIntro) {
        s.mode[i] = MODE.WAIT;
        s.px[i] = -9999;
        s.py[i] = -9999;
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
      if (docked) {
        dockedReached = true;
        dockFade = 0;
      }
    }
    brush.radius = Math.min(C.cursor.maxRadius, Math.max(C.cursor.minRadius, viewW * C.cursor.radius));
    needsDraw = true;
  }

  function finishIntro() {
    if (!introDone) performance.mark("tessa:intro-end", { detail: { introTime: t } });
    introDone = true;
    t = Math.max(t, INTRO_END);
    opts.onFrame?.(INTRO_END);
  }

  function startFlight(toLogo: boolean) {
    flightT = 0;
    dockedReached = false;
    dockFade = 1;
    const w = Math.max(1, word.right - word.left);
    const h = Math.max(1, word.bottom - word.top);
    const lcy = (logoBox.top + logoBox.bottom) / 2;
    const bundles = C.dock.bundles;
    const lcx = (logoBox.left + logoBox.right) / 2;
    const spread = C.dock.spread * scale;
    for (let i = 0; i < s.n; i++) {
      const fx = (s.tx[i] - word.left) / w;
      // Ribbons draw from the whole block (hashed index), so each one is a thin line that frays into the letters.
      const b = Math.min(bundles - 1, Math.floor(((Math.imul(i, 2654435761) >>> 0) / 4294967296) * bundles));
      const off = (b - (bundles - 1) / 2) * spread;
      // Shared control points per ribbon (reference frames 241-251): the ribbons first run left past the block,
      // just below its top, then turn up and in to the logo.
      s.fcx[i] = word.left - w * 0.55 + off * 0.8;
      s.fcy[i] = word.top + h * 0.35 + off * 0.6;
      s.fc2x[i] = lcx + w * 0.15 + off * 0.9;
      s.fc2y[i] = lcy + h * 0.55 + off * 0.5;
      // The block dissolves from the left edge when docking, from the right when coming back.
      s.fdelay[i] = (toLogo ? fx : 1 - fx) * C.dock.stagger + s.seed[i] * C.dock.drain;
      s.fx0[i] = s.px[i];
      s.fy0[i] = s.py[i];
      s.mode[i] = toLogo ? MODE.DOCK : MODE.UNDOCK;
    }
    wake();
  }

  /** Advance the simulation one frame and fill the GPU buffers. */
  let marked = false;
  function simulate(dt: number, clockDt: number) {
    if (!marked && !introDone) {
      marked = true;
      // Wall-clock anchor of intro t = 0, visible in the DevTools performance panel.
      performance.mark("tessa:intro-start");
    }
    if (!introDone) {
      t += clockDt;
      opts.onFrame?.(t);
      if (t >= INTRO_END) finishIntro();
    }
    flightT += clockDt;
    const S = introDone ? 1 : solidProgress(t);
    const springP = { ...(t < C.timeline.solidifyEnd ? C.physics.intro : C.physics.rest), maxSpeed: C.physics.maxSpeed, wander: C.physics.wander };
    const cursorOn = brush.active && t >= C.timeline.uiFadeStart && !docked;
    const b: Brush = cursorOn ? brush : { ...brush, active: false };
    const widthEdge = C.streams.widthEdge * scale;
    const widthEnd = C.streams.widthEnd * scale;
    const dockW = C.dock.width * scale;
    const dur = C.dock.duration;

    let parked = 0;
    let settled = 0;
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
        mode = s.mode[i] = MODE.PATH;
      }

      if (mode === MODE.PATH) {
        const st = streams[s.stream[i]];
        const arc = (t - s.launch[i]) * s.speed[i];
        const u = arc / st.length;
        const k = Math.min(st.pts.length / 2 - 1, Math.floor(arc / st.step));
        const wdt = widthEdge + (widthEnd - widthEdge) * Math.pow(Math.min(1, u), 1.6);
        const wob = Math.sin(s.seed[i] * 43.7 + t * 2.3) * 0.22;
        const lat = (s.lat[i] + wob) * wdt;
        const x = st.pts[k * 2] + st.nrm[k * 2] * lat;
        const y = st.pts[k * 2 + 1] + st.nrm[k * 2 + 1] * lat;
        s.px[i] = x;
        s.py[i] = y;
        if (u >= 1) {
          s.mode[i] = MODE.FREE;
          s.vx[i] = st.tan[k * 2] * s.speed[i] * C.physics.handoff;
          s.vy[i] = st.tan[k * 2 + 1] * s.speed[i] * C.physics.handoff;
        }
        points[o] = x;
        points[o + 1] = y;
        points[o + 2] = s.galpha[i];
        continue;
      }

      if (mode === MODE.DOCK || mode === MODE.UNDOCK) {
        const u = Math.min(1, Math.max(0, (flightT - s.fdelay[i]) / dur));
        const e = easeInOutQuad(u);
        const ex = mode === MODE.DOCK ? s.lx[i] : s.tx[i];
        const ey = mode === MODE.DOCK ? s.ly[i] : s.ty[i];
        const ie = 1 - e;
        const side = Math.sin(Math.PI * e) * s.lat[i] * dockW;
        // Cubic bezier: start -> c1 -> c2 -> end. Undocking flies the same curve backwards.
        const toLogo = mode === MODE.DOCK;
        const c1x = toLogo ? s.fcx[i] : s.fc2x[i];
        const c1y = toLogo ? s.fcy[i] : s.fc2y[i];
        const c2x = toLogo ? s.fc2x[i] : s.fcx[i];
        const c2y = toLogo ? s.fc2y[i] : s.fcy[i];
        const a = ie * ie * ie;
        const bb = 3 * ie * ie * e;
        const cc = 3 * ie * e * e;
        const d3 = e * e * e;
        let x = a * s.fx0[i] + bb * c1x + cc * c2x + d3 * ex;
        let y = a * s.fy0[i] + bb * c1y + cc * c2y + d3 * ey;
        x += side * 0.6;
        y -= side * 0.8;
        s.px[i] = x;
        s.py[i] = y;
        if (u >= 1) {
          if (mode === MODE.DOCK) s.mode[i] = MODE.DOCKED;
          else {
            s.mode[i] = MODE.FREE;
            s.vx[i] = 0;
            s.vy[i] = 0;
          }
        }
        points[o] = x;
        points[o + 1] = y;
        points[o + 2] = u > 0 ? Math.max(s.galpha[i], 0.7) : mode === MODE.UNDOCK ? 1 : 0;
        if (u <= 0 && mode === MODE.DOCK) {
          // Not departed yet: still part of the crisp wordmark.
          mask[s.cell[i]] = 255;
          points[o + 2] = 0;
        }
        continue;
      }

      if (mode === MODE.DOCKED) {
        points[o] = s.lx[i];
        points[o + 1] = s.ly[i];
        points[o + 2] = 1;
        parked++;
        continue;
      }

      // FREE: physics.
      const d = stepFree(s, i, dt, springP, b, noise, t);
      const home = S * (1 - smoothstep(0.4, 1.6, d));
      mask[s.cell[i]] = Math.round(home * 255);
      alpha = s.galpha[i] * (1 - home);
      if (S < 1) alpha = Math.max(alpha, s.galpha[i] * 0.85 * (1 - S));
      points[o] = s.px[i];
      points[o + 1] = s.py[i];
      points[o + 2] = alpha;
      if (d < 0.2 && Math.abs(s.vx[i]) + Math.abs(s.vy[i]) < 1) settled++;
    }

    if (docked && parked === s.n && !dockedReached) {
      dockedReached = true;
      opts.onDocked?.(true);
    }
    if (dockedReached) dockFade = Math.max(0, dockFade - dt / 0.18);

    // Sleep when the wordmark is at rest and the brush is away.
    const near =
      brush.active &&
      brush.x > word.left - brush.radius &&
      brush.x < word.right + brush.radius &&
      brush.y > word.top - brush.radius &&
      brush.y < word.bottom + brush.radius;
    if (introDone && !docked && settled === s.n && !near) {
      for (let i = 0; i < s.n; i++) {
        s.px[i] = s.tx[i];
        s.py[i] = s.ty[i];
        s.vx[i] = 0;
        s.vy[i] = 0;
        points[i * 3 + 2] = 0;
        mask[s.cell[i]] = 255;
      }
      sleeping = true;
    }
    if (introDone && docked && dockedReached && dockFade <= 0) sleeping = true;
  }

  function draw() {
    renderer.upload(points, mask);
    renderer.draw({
      viewW,
      viewH,
      dpr,
      grainSize: C.grain.size,
      color,
      quadOpacity: docked && dockedReached ? 0 : 1,
      pointOpacity: docked && dockedReached ? dockFade : 1,
    });
    needsDraw = false;
  }

  function frame(now: number) {
    raf = 0;
    if (destroyed) return;
    // Real elapsed time keeps the intro on the reference's clock even when a frame is slow; long gaps (a hidden
    // tab, a debugger) are clamped. The physics step is capped at 50 ms, where the springs are still stable.
    const elapsed = Math.min(0.25, Math.max(0, (now - last) / 1000));
    last = now;
    simulate(Math.min(elapsed, 0.05), elapsed);
    draw();
    if (!sleeping) raf = requestAnimationFrame(frame);
  }

  function wake() {
    if (destroyed || document.hidden) return;
    sleeping = false;
    if (!raf) {
      last = performance.now();
      raf = requestAnimationFrame(frame);
    }
  }

  function requestDraw() {
    needsDraw = true;
    if (sleeping && !raf && !destroyed) {
      raf = requestAnimationFrame(() => {
        raf = 0;
        if (needsDraw) draw();
      });
    }
  }

  // --- input ---------------------------------------------------------------------------------------------
  function onPointerMove(e: PointerEvent) {
    const now = performance.now();
    const dtp = Math.max(8, now - lastPointer.time) / 1000;
    const vx = (e.clientX - lastPointer.x) / dtp;
    const vy = (e.clientY - lastPointer.y) / dtp;
    // Smooth the cursor velocity a little so a single jumpy event does not fling grains.
    brush.vx = brush.vx * 0.5 + vx * 0.5;
    brush.vy = brush.vy * 0.5 + vy * 0.5;
    brush.x = e.clientX;
    brush.y = e.clientY;
    brush.active = true;
    brush.push = C.cursor.push * scale;
    brush.swirl = C.cursor.swirl * scale;
    brush.drag = C.cursor.drag;
    lastPointer = { x: e.clientX, y: e.clientY, time: now };
    if (
      introDone &&
      !docked &&
      e.clientX > word.left - brush.radius &&
      e.clientX < word.right + brush.radius &&
      e.clientY > word.top - brush.radius &&
      e.clientY < word.bottom + brush.radius
    )
      wake();
  }
  function onPointerLeave() {
    brush.active = false;
  }
  function onPointerUp(e: PointerEvent) {
    // A finger lifted from the screen is no longer a brush; a mouse keeps hovering.
    if (e.pointerType !== "mouse") brush.active = false;
  }

  let resizeTimer = 0;
  function onResize() {
    window.clearTimeout(resizeTimer);
    resizeTimer = window.setTimeout(() => {
      if (destroyed) return;
      if (window.innerWidth === viewW && window.innerHeight === viewH && deviceProfile().dpr === dpr) return;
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

  window.addEventListener("pointermove", onPointerMove, { passive: true });
  window.addEventListener("pointerdown", onPointerMove, { passive: true });
  document.documentElement.addEventListener("pointerleave", onPointerLeave);
  window.addEventListener("pointerup", onPointerUp, { passive: true });
  window.addEventListener("pointercancel", onPointerUp, { passive: true });
  window.addEventListener("blur", onPointerLeave);
  window.addEventListener("resize", onResize);
  document.addEventListener("visibilitychange", onVisibility);

  build(true);
  wake();

  return {
    setColor(rgb) {
      color = rgb;
      if (sleeping) requestDraw();
    },
    setDocked(next) {
      if (next === docked) return;
      if (!introDone) skip();
      docked = next;
      if (!next && dockedReached) opts.onDocked?.(false);
      startFlight(next);
    },
    skipIntro: skip,
    get introDone() {
      return introDone;
    },
    destroy() {
      destroyed = true;
      if (raf) cancelAnimationFrame(raf);
      window.clearTimeout(resizeTimer);
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerdown", onPointerMove);
      document.documentElement.removeEventListener("pointerleave", onPointerLeave);
      window.removeEventListener("pointerup", onPointerUp);
      window.removeEventListener("pointercancel", onPointerUp);
      window.removeEventListener("blur", onPointerLeave);
      window.removeEventListener("resize", onResize);
      document.removeEventListener("visibilitychange", onVisibility);
      renderer.dispose();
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
