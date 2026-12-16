"use client";

/** Flip card for the landing sections: rolls over to show its back face (details below). */

import * as React from "react";
import styles from "./sections.module.css";

/*
 * Direction-aware 3D cube card: on hover the card rolls over the edge the pointer came in from and shows its back
 * face; it rolls back out over the edge the pointer leaves by. Tap toggles on touch screens; keyboard focus shows the
 * back from below, and Enter or Space flips it. Technique after Noel Delgado's "Direction Aware 3D Cube Animation"
 * (see README credits), written here from scratch for React.
 *
 * The roll is one CSS transition on the turning wrapper (transform only), driven straight from the DOM: no React
 * render per hover, a re-entry while the same roll runs is ignored, and a reversal mid-roll turns back from where the
 * cube is (a transition reverses smoothly; restarting a keyframe animation would jump and flicker).
 */
const DIRS = ["top", "right", "bottom", "left"] as const;
type Dir = (typeof DIRS)[number];
const AXIS: Record<Dir, string> = { top: "-1, 0, 0", right: "0, -1, 0", bottom: "1, 0, 0", left: "0, 1, 0" };
const turned = (d: Dir) => `rotate3d(${AXIS[d]}, 90deg)`;
const FLAT = "rotate3d(1, 0, 0, 0deg)";

function edgeOf(el: HTMLElement, x: number, y: number): Dir {
  const r = el.getBoundingClientRect();
  const w = r.width;
  const h = r.height;
  const dx = (x - r.left - w / 2) * (w > h ? h / w : 1);
  const dy = (y - r.top - h / 2) * (h > w ? w / h : 1);
  return DIRS[Math.round(Math.atan2(dy, dx) / (Math.PI / 2) + 5) % 4];
}

export function CubeCard({ label, front, back }: { label: string; front: React.ReactNode; back: React.ReactNode }) {
  const ref = React.useRef<HTMLDivElement>(null);
  const turnRef = React.useRef<HTMLDivElement>(null);
  const st = React.useRef({ open: false, moving: false, dir: "bottom" as Dir });
  const pointer = React.useRef("mouse");

  const place = (el: HTMLElement, d: Dir) => {
    const r = el.getBoundingClientRect();
    // The cube is as deep as half the side it rolls over; the back face waits folded along that edge.
    el.style.setProperty("--depth", `${(d === "left" || d === "right" ? r.width : r.height) / 2}px`);
    el.dataset.dir = d;
    st.current.dir = d;
  };

  const roll = (open: boolean, d: Dir) => {
    const el = ref.current;
    const turn = turnRef.current;
    if (!el || !turn) return;
    const cur = st.current;
    if (cur.open === open) return;
    if (!cur.moving) {
      if (open) place(el, d);
      else if (d !== cur.dir) {
        // Fully open: move the back face to the leave edge. Both turned states show the same flat back face, so the
        // swap is invisible; then roll out over that edge.
        turn.style.transition = "none";
        place(el, d);
        turn.style.transform = turned(d);
        void turn.offsetWidth;
        turn.style.transition = "";
      }
    }
    cur.open = open;
    cur.moving = true;
    el.dataset.open = String(open);
    turn.style.willChange = "transform";
    turn.style.transform = open ? turned(cur.dir) : FLAT;
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(done, 700);
  };

  // Only a finished roll settles the cube. A reversal cancels the running transition (transitioncancel) while the
  // reverse roll is still turning, so that event is ignored; a timer covers a transitionend that never comes.
  const timer = React.useRef(0);
  const done = () => {
    window.clearTimeout(timer.current);
    st.current.moving = false;
    if (turnRef.current) turnRef.current.style.willChange = "";
  };
  const settle = (e: React.TransitionEvent) => {
    if (e.target !== turnRef.current || e.propertyName !== "transform") return;
    done();
  };
  React.useEffect(() => () => window.clearTimeout(timer.current), []);
  const toggle = () => roll(!st.current.open, "bottom");

  return (
    <div
      ref={ref}
      className={styles.cube}
      tabIndex={0}
      // A group, not a button: a button's content is presentational, and both faces must stay readable.
      role="group"
      aria-label={label}
      aria-roledescription="flip card"
      onPointerEnter={(e) => e.pointerType === "mouse" && roll(true, edgeOf(e.currentTarget, e.clientX, e.clientY))}
      onPointerLeave={(e) => e.pointerType === "mouse" && roll(false, edgeOf(e.currentTarget, e.clientX, e.clientY))}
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
      onFocus={(e) => e.currentTarget.matches(":focus-visible") && roll(true, "bottom")}
      onBlur={() => roll(false, "bottom")}
    >
      <div ref={turnRef} className={styles.cubeTurn} onTransitionEnd={settle}>
        <div className={styles.cubeFront}>
          {front}
          {/* Says "this turns over" without a sentence: a small turn arrow that swings when the card is pointed at. */}
          <svg className={styles.flipGlyph} viewBox="0 0 16 16" aria-hidden>
            <path d="M12.5 6.5A5 5 0 1 0 13 10" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
            <path d="M13 3v3.6H9.4" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </div>
        <div className={styles.cubeBack}>{back}</div>
      </div>
    </div>
  );
}
