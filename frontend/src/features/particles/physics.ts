/**
 * Particle physics: a damped spring to the home pixel plus the cursor brush, integrated with semi-implicit
 * (symplectic) Euler:
 *
 *   a = k * (home - x) - c * v + brush(x) + wander(x)
 *   v += a * dt
 *   x += v * dt            (uses the *new* velocity, which keeps the spring stable at large dt)
 *
 * k is stiffness and c damping, both per second. Critical damping is c = 2 * sqrt(k); the rest preset sits
 * just under it, so a brushed trail heals in about 1.3 s without visible overshoot, then every
 * particle snaps exactly home (see stepParticle).
 */
import { curl2D } from "./noise";

export interface ParticleState {
  n: number;
  px: Float32Array;
  py: Float32Array;
  vx: Float32Array;
  vy: Float32Array;
  /** Home pixel (wordmark). */
  tx: Float32Array;
  ty: Float32Array;
  /** Home pixel in the small top-left logo (many particles share one). */
  lx: Float32Array;
  ly: Float32Array;
  /** Ink coverage of the home cell, grain opacity, random seed 0..1. */
  cov: Float32Array;
  galpha: Float32Array;
  seed: Float32Array;
  /** Index into the mask grid. */
  cell: Uint32Array;
  mode: Uint8Array;
  /** Intro: stream index, launch time (s), speed (px/s), lateral offset -1..1. */
  stream: Uint8Array;
  launch: Float32Array;
  speed: Float32Array;
  lat: Float32Array;
  /** Flight (dock/undock): start point, the two cubic bezier control points (shared per ribbon), start delay (s). */
  fx0: Float32Array;
  fy0: Float32Array;
  fcx: Float32Array;
  fcy: Float32Array;
  fc2x: Float32Array;
  fc2y: Float32Array;
  fdelay: Float32Array;
}

export const MODE = {
  /** Intro: not launched yet. */
  WAIT: 0,
  /** Intro: travelling along its stream. */
  PATH: 1,
  /** Physics: spring to home + brush. */
  FREE: 2,
  /** Kinematic flight to the logo. */
  DOCK: 3,
  /** Parked on the logo. */
  DOCKED: 4,
  /** Kinematic flight back to the wordmark; becomes FREE on arrival. */
  UNDOCK: 5,
  /** Exactly home and still: not simulated until the brush reaches it. */
  REST: 6,
} as const;

/**
 * The cursor brush as a trail: the last few pointer samples form capsule segments, so the disturbance follows the
 * cursor's path (a U-turn leaves a U-shaped wake) instead of being one round hole. Each segment is an ellipse
 * stretched along the motion, its strength scales with cursor speed (a resting cursor pushes nothing), it fades
 * with age, and its rim is roughened by noise so the hole is never a perfect circle.
 */
export interface BrushSegment {
  ax: number;
  ay: number;
  bx: number;
  by: number;
  /** Unit direction of motion along the segment. */
  dx: number;
  dy: number;
  /** Cursor velocity over the segment, px/s. */
  vx: number;
  vy: number;
  /** Speed factor times age fade. Zero means the segment does nothing. */
  weight: number;
  /** Ellipse stretch along the motion (1 = round). */
  stretch: number;
}

export interface Brush {
  active: boolean;
  segments: BrushSegment[];
  /** Bounding box of every segment, grown by the largest rim (quick reject). */
  minX: number;
  minY: number;
  maxX: number;
  maxY: number;
  radius: number;
  push: number;
  swirl: number;
  drag: number;
  /** Rim roughness: the radius varies by +- this fraction with position. */
  edgeNoise: number;
}

export function emptyBrush(): Brush {
  return { active: false, segments: [], minX: 0, minY: 0, maxX: 0, maxY: 0, radius: 40, push: 0, swirl: 0, drag: 0, edgeNoise: 0 };
}

export interface PointerSample {
  x: number;
  y: number;
  /** Seconds, on the same clock as `now` in buildTrail. */
  t: number;
}

export interface TrailParams {
  /** How long a pointer sample keeps pushing, s. */
  life: number;
  /** Cursor speed (px/s) below which the brush does nothing, and the speed of full strength. */
  minSpeed: number;
  fullSpeed: number;
  /** Strength cap, as a multiple of full strength, for very fast flicks. */
  maxWeight: number;
  /** Extra ellipse stretch along the motion at full strength. */
  stretch: number;
}

/** Window (s) over which pointer speed is measured. */
const SPEED_WINDOW = 1 / 60;

/** Turn recent pointer samples into brush segments. Returns false when nothing is pushing any more. */
export function buildTrail(brush: Brush, samples: readonly PointerSample[], now: number, p: TrailParams): boolean {
  const segs = brush.segments;
  segs.length = 0;
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  let maxStretch = 1;
  for (let k = 1; k < samples.length; k++) {
    const a = samples[k - 1];
    const b = samples[k];
    const age = now - b.t;
    if (age > p.life || age < -0.5) continue;
    const dt = Math.max(1 / 240, b.t - a.t);
    const ex = b.x - a.x;
    const ey = b.y - a.y;
    const len = Math.hypot(ex, ey);
    if (len < 0.01) continue;
    // Speed over the last ~16 ms, not between two raw samples: a 1000 Hz mouse resting under a hand reports
    // sub-pixel jitter 1 ms apart, which per sample reads as a fast stroke and would keep stirring the letters.
    let j = k - 1;
    while (j > 0 && b.t - samples[j - 1].t <= SPEED_WINDOW) j--;
    const w = samples[j];
    const span = Math.max(1 / 240, b.t - w.t);
    const speed = Math.max(len / Math.max(dt, SPEED_WINDOW), Math.hypot(b.x - w.x, b.y - w.y) / Math.max(span, SPEED_WINDOW * 0.5));
    const sf = Math.min(p.maxWeight, Math.max(0, (speed - p.minSpeed) / (p.fullSpeed - p.minSpeed)));
    const weight = sf * (1 - Math.max(0, age) / p.life);
    if (weight <= 0.001) continue;
    const stretch = 1 + p.stretch * sf;
    maxStretch = Math.max(maxStretch, stretch);
    segs.push({ ax: a.x, ay: a.y, bx: b.x, by: b.y, dx: ex / len, dy: ey / len, vx: ex / dt, vy: ey / dt, weight, stretch });
    minX = Math.min(minX, a.x, b.x);
    minY = Math.min(minY, a.y, b.y);
    maxX = Math.max(maxX, a.x, b.x);
    maxY = Math.max(maxY, a.y, b.y);
  }
  const r = brush.radius * (1 + brush.edgeNoise) * maxStretch;
  brush.active = segs.length > 0;
  brush.minX = minX - r;
  brush.minY = minY - r;
  brush.maxX = maxX + r;
  brush.maxY = maxY + r;
  return brush.active;
}

/** True when the point is inside the brush's bounding box. */
export function inBrush(b: Brush, x: number, y: number): boolean {
  return b.active && x > b.minX && x < b.maxX && y > b.minY && y < b.maxY;
}

const force = new Float32Array(2);

/** Brush acceleration on a particle at (x, y) moving at (vx, vy), written to `force`. */
function brushForce(b: Brush, x: number, y: number, vx: number, vy: number, noise: (x: number, y: number) => number) {
  force[0] = 0;
  force[1] = 0;
  if (!inBrush(b, x, y)) return;
  const rim = b.radius * (1 + b.edgeNoise * noise(x * 0.045, y * 0.045));
  for (let k = 0; k < b.segments.length; k++) {
    const g = b.segments[k];
    const sx = g.bx - g.ax;
    const sy = g.by - g.ay;
    const u = Math.min(1, Math.max(0, ((x - g.ax) * sx + (y - g.ay) * sy) / (sx * sx + sy * sy)));
    const ox = x - (g.ax + sx * u);
    const oy = y - (g.ay + sy * u);
    // Ellipse metric: distance along the motion counts less, so the wake stretches with the stroke.
    const along = (ox * g.dx + oy * g.dy) / g.stretch;
    const across = -ox * g.dy + oy * g.dx;
    const dist = Math.sqrt(along * along + across * across);
    if (dist >= rim) continue;
    const fall = (1 - dist / rim) * g.weight;
    const od = Math.hypot(ox, oy) + 1e-3;
    const nx = ox / od;
    const ny = oy / od;
    force[0] += (nx * b.push - ny * b.swirl) * fall + (g.vx - vx) * b.drag * fall;
    force[1] += (ny * b.push + nx * b.swirl) * fall + (g.vy - vy) * b.drag * fall;
  }
}

export interface SpringParams {
  stiffness: number;
  damping: number;
  maxSpeed: number;
  wander: number;
}

export function createState(n: number): ParticleState {
  const f = () => new Float32Array(n);
  return {
    n,
    px: f(),
    py: f(),
    vx: f(),
    vy: f(),
    tx: f(),
    ty: f(),
    lx: f(),
    ly: f(),
    cov: f(),
    galpha: f(),
    seed: f(),
    cell: new Uint32Array(n),
    mode: new Uint8Array(n),
    stream: new Uint8Array(n),
    launch: f(),
    speed: f(),
    lat: f(),
    fx0: f(),
    fy0: f(),
    fcx: f(),
    fcy: f(),
    fc2x: f(),
    fc2y: f(),
    fdelay: f(),
  };
}

const curl = new Float32Array(2);

/**
 * One semi-implicit Euler step for particle i. Returns its distance from home after the step.
 * `noise` and `time` drive the curl-noise wander of displaced grains.
 */
export function stepFree(
  s: ParticleState,
  i: number,
  dt: number,
  p: SpringParams,
  brush: Brush,
  noise: (x: number, y: number) => number,
  time: number,
): number {
  let x = s.px[i];
  let y = s.py[i];
  let vx = s.vx[i];
  let vy = s.vy[i];
  const dxh = s.tx[i] - x;
  const dyh = s.ty[i] - y;

  let ax = p.stiffness * dxh - p.damping * vx;
  let ay = p.stiffness * dyh - p.damping * vy;

  if (brush.active) {
    brushForce(brush, x, y, vx, vy, noise);
    ax += force[0];
    ay += force[1];
  }

  const disp2 = dxh * dxh + dyh * dyh;
  if (disp2 > 4 && p.wander > 0) {
    const amt = Math.min(1, Math.sqrt(disp2) / 30) * p.wander;
    curl2D(noise, x * 0.012 + s.seed[i] * 0.3, y * 0.012 + time * 0.25, curl);
    ax += curl[0] * amt;
    ay += curl[1] * amt;
  }

  vx += ax * dt;
  vy += ay * dt;
  const sp2 = vx * vx + vy * vy;
  if (sp2 > p.maxSpeed * p.maxSpeed) {
    const k = p.maxSpeed / Math.sqrt(sp2);
    vx *= k;
    vy *= k;
  }
  x += vx * dt;
  y += vy * dt;
  s.px[i] = x;
  s.py[i] = y;
  s.vx[i] = vx;
  s.vy[i] = vy;
  const ex = s.tx[i] - x;
  const ey = s.ty[i] - y;
  return Math.sqrt(ex * ex + ey * ey);
}

export interface SettleParams {
  /** A particle closer than this to home (px) ... */
  distance: number;
  /** ... and slower than this (px/s) snaps exactly home and stops simulating. */
  speed: number;
}

/**
 * One step for a particle that is FREE or at REST. A resting particle costs nothing until the brush reaches it.
 * A free particle springs home; once it is within `settle.distance` and nearly still it snaps to its exact home
 * pixel with zero velocity and rests, so the wordmark ends pixel-identical to the untouched one.
 * Returns the distance from home (0 at rest).
 */
export function stepParticle(
  s: ParticleState,
  i: number,
  dt: number,
  p: SpringParams,
  brush: Brush,
  noise: (x: number, y: number) => number,
  time: number,
  settle: SettleParams,
): number {
  if (s.mode[i] === MODE.REST) {
    if (!inBrush(brush, s.px[i], s.py[i])) return 0;
    s.mode[i] = MODE.FREE;
  }
  const d = stepFree(s, i, dt, p, brush, noise, time);
  if (d < settle.distance && s.vx[i] * s.vx[i] + s.vy[i] * s.vy[i] < settle.speed * settle.speed && !inBrush(brush, s.px[i], s.py[i])) {
    s.px[i] = s.tx[i];
    s.py[i] = s.ty[i];
    s.vx[i] = 0;
    s.vy[i] = 0;
    s.mode[i] = MODE.REST;
    return 0;
  }
  return d;
}
