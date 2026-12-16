/**
 * Pure-logic tests for the particle physics (no DOM, no WebGL). Run: npm run test:unit
 */
import assert from "node:assert/strict";
import { test } from "node:test";
import { PARTICLE_CONFIG as C } from "../config";
import { createFixedStepper } from "../clock";
import { createNoise2D } from "../noise";
import { buildTrail, createState, emptyBrush, MODE, stepParticle, type ParticleState, type PointerSample } from "../physics";

const noise = createNoise2D(11);
const spring = { ...C.physics.rest, maxSpeed: C.physics.maxSpeed, wander: C.physics.wander };

/** A 60 x 24 block of resting particles, 2 px apart: a stand-in for a few letters. */
function block(): ParticleState {
  const s = createState(60 * 24);
  for (let j = 0; j < 24; j++)
    for (let i = 0; i < 60; i++) {
      const k = j * 60 + i;
      s.tx[k] = s.px[k] = 200 + i * 2;
      s.ty[k] = s.py[k] = 200 + j * 2;
      s.seed[k] = ((k * 2654435761) >>> 0) / 4294967296;
      s.mode[k] = MODE.REST;
    }
  return s;
}

/** The cursor sweeps left to right through the block at ~1200 px/s for 0.1 s, then stops. Pointer samples at 120 Hz. */
function strokeAt(time: number): PointerSample[] {
  const out: PointerSample[] = [];
  for (let k = 0; k <= 12; k++) {
    const t = k / 120;
    if (t > time) break;
    out.push({ x: 180 + 1200 * t, y: 222 + 30 * Math.sin(t * 30), t });
  }
  return out;
}

interface Run {
  s: ParticleState;
  maxDisp: number;
  settledAt: number;
  snapshots: Map<number, Float32Array>;
}

/** Simulate with the fixed-step clock fed by frames of `frameDt` seconds, for `seconds`. */
function run(frameDt: number, seconds: number, snapshotSteps: number[] = []): Run {
  const s = block();
  const brush = emptyBrush();
  brush.radius = 35;
  brush.push = C.cursor.push;
  brush.swirl = C.cursor.swirl;
  brush.drag = C.cursor.drag;
  brush.edgeNoise = C.cursor.edgeNoise;
  let time = 0;
  let maxDisp = 0;
  let settledAt = -1;
  let steps = 0;
  const snapshots = new Map<number, Float32Array>();
  const stepper = createFixedStepper(C.sim.step, C.sim.maxSteps, (h) => {
    time += h;
    steps++;
    buildTrail(brush, strokeAt(time), time, C.cursor.trail);
    let resting = 0;
    for (let i = 0; i < s.n; i++) {
      const d = stepParticle(s, i, h, spring, brush, noise, time, C.settle);
      maxDisp = Math.max(maxDisp, d);
      if (s.mode[i] === MODE.REST) resting++;
    }
    if (resting === s.n && !brush.active && settledAt < 0 && time > 0.15) settledAt = time;
    if (resting < s.n) settledAt = -1;
    if (snapshotSteps.includes(steps)) snapshots.set(steps, Float32Array.from([...s.px, ...s.py]));
  });
  for (let f = 0; f * frameDt < seconds; f++) stepper.advance(frameDt);
  return { s, maxDisp, settledAt, snapshots };
}

test("a brushed block heals: every particle back on its exact pixel within the reference heal time", () => {
  const r = run(1 / 60, 3);
  assert.ok(r.maxDisp > 15, `the stroke should open a real hole (max displacement ${r.maxDisp.toFixed(1)} px)`);
  assert.ok(r.settledAt > 0, "every particle should settle");
  // Reference: the letters are whole again ~0.6 s after the cursor leaves (post720.mp4, ~6.43 s to ~7.05 s). The stroke here ends at 0.1 s.
  assert.ok(r.settledAt - 0.1 <= 0.8, `settled ${(r.settledAt - 0.1).toFixed(2)} s after the stroke, want <= 0.8 s`);
  for (let i = 0; i < r.s.n; i++) {
    assert.equal(r.s.mode[i], MODE.REST);
    assert.equal(r.s.px[i], r.s.tx[i]);
    assert.equal(r.s.py[i], r.s.ty[i]);
    assert.equal(r.s.vx[i], 0);
  }
  console.log(`max displacement ${r.maxDisp.toFixed(1)} px, healed ${(r.settledAt - 0.1).toFixed(2)} s after the stroke`);
});

test("a cursor resting on the letters pushes nothing", () => {
  const s = block();
  const brush = emptyBrush();
  brush.radius = 35;
  brush.push = C.cursor.push;
  const still: PointerSample[] = [
    { x: 250, y: 220, t: 0 },
    { x: 250, y: 220, t: 0.01 },
    { x: 250, y: 220, t: 0.02 },
  ];
  assert.equal(buildTrail(brush, still, 0.02, C.cursor.trail), false);
  for (let i = 0; i < s.n; i++) assert.equal(stepParticle(s, i, C.sim.step, spring, brush, noise, 0, C.settle), 0);
});

test("positions over time are identical at 60 Hz and 144 Hz (fixed-step clock)", () => {
  const at = [24, 60, 120, 240];
  const a = run(1 / 60, 2.1, at);
  const b = run(1 / 144, 2.1, at);
  for (const k of at) {
    const x = a.snapshots.get(k);
    const y = b.snapshots.get(k);
    assert.ok(x && y, `snapshot at step ${k}`);
    assert.deepEqual(x, y, `state after ${k} steps differs between 60 and 144 Hz`);
  }
});

test("the fixed-step clock runs the same number of steps for the same elapsed time", () => {
  for (const hz of [30, 60, 75, 120, 144, 165, 240]) {
    let n = 0;
    const st = createFixedStepper(1 / 120, 8, () => n++);
    for (let f = 0; f < hz * 2; f++) st.advance(1 / hz);
    assert.ok(Math.abs(n - 240) <= 1, `${hz} Hz ran ${n} steps in 2 s`);
  }
});
