"use client";

/** Animated dot grid on a canvas behind the dark Proof band of the landing page. */

import * as React from "react";
import { motionAllowed } from "@/lib/motion/config";
import styles from "./sections.module.css";

/*
 * A quiet field of dots behind the dark band: a grid seen in slight perspective, swelling in a slow wave and leaning
 * a little toward the pointer. Plain canvas 2D, drawn in the band's own ink at low opacity; it only runs while the
 * band is on screen and stays still with reduced motion.
 */
const GAP = 26;

export function DotField() {
  const ref = React.useRef<HTMLCanvasElement>(null);

  React.useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    const moving = motionAllowed();
    let w = 0;
    let h = 0;
    let dpr = 1;
    let ink = "#fff";
    let raf = 0;
    let visible = false;
    let mx = 0;
    let my = 0;
    let sx = 0;
    let sy = 0;

    const draw = (time: number) => {
      ctx.clearRect(0, 0, w, h);
      ctx.fillStyle = ink;
      const t = time / 1000;
      sx += (mx - sx) * 0.04;
      sy += (my - sy) * 0.04;
      for (let y = GAP / 2; y < h + GAP; y += GAP) {
        for (let x = GAP / 2; x < w + GAP; x += GAP) {
          const wave = Math.sin(x * 0.006 + t * 0.5) * Math.cos(y * 0.008 - t * 0.35);
          const z = 0.5 + 0.5 * wave;
          const px = x + sx * 10 * z;
          const py = y + sy * 10 * z;
          ctx.globalAlpha = 0.08 + 0.22 * z;
          const r = 0.7 + 0.9 * z;
          ctx.fillRect(px - r, py - r, r * 2, r * 2);
        }
      }
      ctx.globalAlpha = 1;
    };
    const loop = (time: number) => {
      draw(time);
      raf = visible && moving ? requestAnimationFrame(loop) : 0;
    };
    const start = () => {
      if (!raf) raf = requestAnimationFrame(loop);
    };
    const fit = () => {
      dpr = Math.min(2, window.devicePixelRatio || 1);
      w = canvas.clientWidth;
      h = canvas.clientHeight;
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ink = getComputedStyle(canvas).color;
      start();
    };
    const onMove = (e: PointerEvent) => {
      mx = e.clientX / window.innerWidth - 0.5;
      my = e.clientY / window.innerHeight - 0.5;
    };
    const ro = new ResizeObserver(fit);
    ro.observe(canvas);
    const io = new IntersectionObserver((es) => {
      visible = es.some((e) => e.isIntersecting);
      if (visible) start();
    });
    io.observe(canvas);
    // The band flips colour with the theme: pick up the new ink.
    const mo = new MutationObserver(fit);
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    if (moving) window.addEventListener("pointermove", onMove, { passive: true });
    return () => {
      ro.disconnect();
      io.disconnect();
      mo.disconnect();
      window.removeEventListener("pointermove", onMove);
      cancelAnimationFrame(raf);
    };
  }, []);

  return <canvas ref={ref} className={styles.dots} aria-hidden />;
}
