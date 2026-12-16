/**
 * Particle physics: a damped spring to the home pixel plus the cursor brush, integrated with semi-implicit
 * (symplectic) Euler:
 *
 *   a = k * (home - x) - c * v + brush(x) + wander(x)
 *   v += a * dt
 *   x += v * dt            (uses the *new* velocity, which keeps the spring stable at large dt)
 *
 * k is stiffness and c damping, both per second. Critical damping is c = 2 * sqrt(k); the rest preset
 * (k = 10, c = 5.5) is just under it, so a trail heals in ~1.3 s with a barely visible overshoot.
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
} as const;

export interface Brush {
  active: boolean;
  x: number;
  y: number;
  vx: number;
  vy: number;
  radius: number;
  push: number;
  swirl: number;
  drag: number;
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
    const dx = x - brush.x;
    const dy = y - brush.y;
    const d2 = dx * dx + dy * dy;
    const r = brush.radius;
    if (d2 < r * r) {
      const d = Math.sqrt(d2) + 1e-3;
      const fall = 1 - d / r; // 1 at the centre, 0 at the rim
      const nx = dx / d;
      const ny = dy / d;
      ax += nx * brush.push * fall - ny * brush.swirl * fall + (brush.vx - vx) * brush.drag * fall;
      ay += ny * brush.push * fall + nx * brush.swirl * fall + (brush.vy - vy) * brush.drag * fall;
    }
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
