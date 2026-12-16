/**
 * The seven intro streams.
 *
 * Paths were traced from the reference frames (1242x720, frames 40 and 70 at 30 fps): three enter from the top,
 * one from the left, two from the bottom and one from the right, each snaking with two or three soft bends before
 * it reaches the letters. Points are in reference px; `buildStreams` scales them to the viewport, ends each path
 * inside the wordmark, smooths it with a Catmull-Rom spline and resamples it at a fixed arc-length step so a
 * particle's position along it is a single array lookup.
 */
import type { Box } from "./sampler";

type Pt = readonly [number, number];

export const STREAM_PATHS: readonly (readonly Pt[])[] = [
  [[265, -14], [285, 60], [330, 97], [420, 105], [455, 140], [465, 220], [500, 290]],
  [[640, -14], [650, 45], [610, 100], [575, 145], [610, 200], [640, 260], [620, 320]],
  [[940, -14], [890, 30], [880, 100], [890, 170], [840, 210], [760, 235], [700, 280]],
  [[-14, 660], [40, 590], [100, 565], [200, 590], [290, 625], [330, 560], [360, 460], [420, 390]],
  [[580, 734], [595, 670], [560, 620], [520, 570], [560, 520], [610, 470]],
  [[960, 734], [935, 640], [920, 560], [880, 520], [800, 505], [730, 470]],
  [[1256, 580], [1160, 600], [1100, 595], [1060, 520], [1020, 415], [960, 400], [880, 410], [800, 420]],
];

export interface Stream {
  /** Resampled points (x, y interleaved), CSS px. */
  pts: Float32Array;
  /** Unit normals per point (x, y interleaved). */
  nrm: Float32Array;
  /** Unit tangents per point. */
  tan: Float32Array;
  /** Total arc length, CSS px. */
  length: number;
  /** Arc-length step between points, CSS px. */
  step: number;
  /** End point, CSS px. */
  endX: number;
  endY: number;
  /** Arc length at which the path first enters the letter block (grown by the margin), CSS px. */
  enter: number;
}

function catmullRom(p0: number, p1: number, p2: number, p3: number, t: number): number {
  const t2 = t * t;
  const t3 = t2 * t;
  return 0.5 * (2 * p1 + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3);
}

export function buildStreams(vw: number, vh: number, refW: number, refH: number, word: Box, step = 1.5, enterMargin = 10): Stream[] {
  const sx = vw / refW;
  const sy = vh / refH;
  const margin = enterMargin * Math.min(sx, sy);
  const cx = (word.left + word.right) / 2;
  const cy = (word.top + word.bottom) / 2;
  const insetX = (word.right - word.left) * 0.18;
  const insetY = (word.bottom - word.top) * 0.18;

  return STREAM_PATHS.map((path) => {
    const pts: [number, number][] = path.map(([x, y]) => [x * sx, y * sy]);
    // End the stream inside the wordmark: the last traced point, pulled into the ink box.
    const [lx, ly] = pts[pts.length - 1];
    const ex = Math.min(word.right - insetX, Math.max(word.left + insetX, lx + (cx - lx) * 0.12));
    const ey = Math.min(word.bottom - insetY, Math.max(word.top + insetY, ly + (cy - ly) * 0.12));
    pts.push([ex, ey]);

    // Dense polyline along the spline.
    const dense: number[] = [];
    for (let i = 0; i < pts.length - 1; i++) {
      const p0 = pts[Math.max(0, i - 1)];
      const p1 = pts[i];
      const p2 = pts[i + 1];
      const p3 = pts[Math.min(pts.length - 1, i + 2)];
      for (let k = 0; k < 24; k++) {
        const t = k / 24;
        dense.push(catmullRom(p0[0], p1[0], p2[0], p3[0], t), catmullRom(p0[1], p1[1], p2[1], p3[1], t));
      }
    }
    dense.push(ex, ey);

    // Resample at a fixed arc-length step.
    const out: number[] = [dense[0], dense[1]];
    let carry = 0;
    for (let i = 2; i < dense.length; i += 2) {
      const ax = dense[i - 2];
      const ay = dense[i - 1];
      const bx = dense[i];
      const by = dense[i + 1];
      const seg = Math.hypot(bx - ax, by - ay);
      let d = step - carry;
      while (d <= seg) {
        const f = d / seg;
        out.push(ax + (bx - ax) * f, ay + (by - ay) * f);
        d += step;
      }
      carry = seg - (d - step);
    }
    const n = out.length / 2;
    const ptsArr = Float32Array.from(out);
    const tan = new Float32Array(n * 2);
    const nrm = new Float32Array(n * 2);
    for (let i = 0; i < n; i++) {
      const a = Math.max(0, i - 1);
      const b = Math.min(n - 1, i + 1);
      let tx = ptsArr[b * 2] - ptsArr[a * 2];
      let ty = ptsArr[b * 2 + 1] - ptsArr[a * 2 + 1];
      const len = Math.hypot(tx, ty) || 1;
      tx /= len;
      ty /= len;
      tan[i * 2] = tx;
      tan[i * 2 + 1] = ty;
      nrm[i * 2] = -ty;
      nrm[i * 2 + 1] = tx;
    }
    let enter = (n - 1) * step;
    for (let i = 0; i < n; i++) {
      const px = ptsArr[i * 2];
      const py = ptsArr[i * 2 + 1];
      if (px > word.left - margin && px < word.right + margin && py > word.top - margin && py < word.bottom + margin) {
        enter = i * step;
        break;
      }
    }
    return { pts: ptsArr, nrm, tan, length: (n - 1) * step, step, endX: ex, endY: ey, enter };
  });
}
