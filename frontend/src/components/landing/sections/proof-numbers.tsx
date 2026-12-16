"use client";

/** Numbers of the landing Proof section: each counts up on a flip card that tells how it was counted. */

import * as React from "react";
import { motionAllowed } from "@/lib/motion/config";
import { CubeCard } from "./cube-card";
import styles from "./sections.module.css";

const COUNT_MS = 1400;

/*
 * The Proof numbers as cube cards: the front shows the number, the back how it was counted. The numbers count up
 * once the list scrolls into view. The final number is always in the layout (an invisible copy sets the width), so
 * nothing shifts or clips while counting, and it is what the server renders and what screen readers read.
 */
export function ProofNumbers({ items }: { items: readonly { value: string; label: string; source: string }[] }) {
  const ref = React.useRef<HTMLUListElement>(null);
  const live = React.useRef<(HTMLSpanElement | null)[]>([]);

  React.useEffect(() => {
    const list = ref.current;
    if (!list || !motionAllowed()) return;
    const r = list.getBoundingClientRect();
    if (r.top < window.innerHeight && r.bottom > 0) return; // already on screen: show the final numbers
    const targets = items.map((it) => Number.parseInt(it.value, 10));
    const set = (p: number) =>
      live.current.forEach((el, i) => {
        if (el && Number.isFinite(targets[i])) el.textContent = String(Math.round(targets[i] * p));
      });
    set(0);
    let raf = 0;
    const io = new IntersectionObserver(
      (es) => {
        if (!es.some((e) => e.isIntersecting)) return;
        io.disconnect();
        const t0 = performance.now();
        const tick = (now: number) => {
          const u = Math.min(1, (now - t0) / COUNT_MS);
          set(1 - Math.pow(1 - u, 3));
          if (u < 1) raf = requestAnimationFrame(tick);
        };
        raf = requestAnimationFrame(tick);
      },
      { threshold: 0.35 },
    );
    io.observe(list);
    return () => {
      io.disconnect();
      cancelAnimationFrame(raf);
      set(1);
    };
  }, [items]);

  return (
    <ul ref={ref} className={styles.numbers}>
      {items.map((p, i) => (
        <li key={p.label}>
          <CubeCard
            label={`${p.value} ${p.label}`}
            front={
              <>
                <span className={styles.number}>
                  <span className={styles.numberSizer} aria-hidden>
                    {p.value}
                  </span>
                  <span
                    className={styles.numberLive}
                    aria-hidden
                    ref={(el) => {
                      live.current[i] = el;
                    }}
                  >
                    {p.value}
                  </span>
                  <span className="sr-only">{p.value}</span>
                </span>
                <span className={styles.numberLabel}>{p.label}</span>
              </>
            }
            back={
              <p>
                <span className={styles.backKicker}>How it was counted</span>
                {p.source}
              </p>
            }
          />
        </li>
      ))}
    </ul>
  );
}
