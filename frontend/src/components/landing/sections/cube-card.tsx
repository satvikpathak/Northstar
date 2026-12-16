"use client";

import * as React from "react";
import styles from "./sections.module.css";

/*
 * Direction-aware 3D cube card: on hover the card rolls over the edge the pointer came in from and shows its back
 * face; it rolls back out the edge the pointer leaves by. Tap toggles on touch screens; keyboard focus shows the
 * back from below, and Enter or Space flips it. Technique after Noel Delgado's "Direction Aware 3D Cube Animation" (see README credits),
 * written here from scratch for React.
 */
const DIRS = ["top", "right", "bottom", "left"] as const;
type Dir = (typeof DIRS)[number];

function edgeOf(el: HTMLElement, x: number, y: number): Dir {
  const r = el.getBoundingClientRect();
  const w = r.width;
  const h = r.height;
  const dx = (x - r.left - w / 2) * (w > h ? h / w : 1);
  const dy = (y - r.top - h / 2) * (h > w ? w / h : 1);
  return DIRS[Math.round(Math.atan2(dy, dx) / (Math.PI / 2) + 5) % 4];
}

export function CubeCard({ label, front, back, ink = false }: { label: string; front: React.ReactNode; back: React.ReactNode; ink?: boolean }) {
  const ref = React.useRef<HTMLDivElement>(null);
  const [state, setState] = React.useState<{ s: "in" | "out"; d: Dir } | null>(null);

  const pointer = React.useRef("mouse");
  const toggle = () => roll(state?.s === "in" ? "out" : "in", "bottom");
  const roll = (s: "in" | "out", d: Dir) => {
    const el = ref.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    // The cube is as deep as the side it rolls over.
    el.style.setProperty("--depth", `${(d === "left" || d === "right" ? r.width : r.height) / 2}px`);
    setState({ s, d });
  };

  return (
    <div
      ref={ref}
      className={styles.cube}
      data-ink={ink || undefined}
      data-state={state?.s}
      data-dir={state?.d}
      tabIndex={0}
      // A group, not a button: a button's content is presentational, and both faces must stay readable.
      role="group"
      aria-label={label}
      aria-roledescription="flip card"
      onPointerEnter={(e) => e.pointerType === "mouse" && roll("in", edgeOf(e.currentTarget, e.clientX, e.clientY))}
      onPointerLeave={(e) => e.pointerType === "mouse" && roll("out", edgeOf(e.currentTarget, e.clientX, e.clientY))}
      onPointerDown={(e) => {
        pointer.current = e.pointerType;
      }}
      // A click only follows a completed tap (never a scroll that ends over the card), so touch toggles here.
      onClick={() => pointer.current !== "mouse" && toggle()}
      onKeyDown={(e) => {
        if (e.key !== "Enter" && e.key !== " ") return;
        e.preventDefault();
        toggle();
      }}
      onFocus={(e) => e.currentTarget.matches(":focus-visible") && roll("in", "bottom")}
      onBlur={() => state?.s === "in" && roll("out", "bottom")}
    >
      <div className={styles.cubeTurn}>
        <div className={styles.cubeFront}>{front}</div>
        <div className={styles.cubeBack}>{back}</div>
      </div>
    </div>
  );
}
