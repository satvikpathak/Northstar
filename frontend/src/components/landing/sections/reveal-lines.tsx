"use client";

/** Headline that reveals its lines as it scrolls into view; used for the landing section titles. */

import * as React from "react";
import { MOTION, motionAllowed } from "@/lib/motion/config";
import styles from "./sections.module.css";

/**
 * A headline whose lines slide up out of their own masks as it scrolls into view (tied to the scroll position where
 * the browser supports scroll-driven animations, otherwise played once when it comes into view). The text is server-rendered
 * plain; after the font has loaded the lines are measured and wrapped (transforms only, so nothing moves in the
 * layout). Text already on screen is never hidden, and reduced motion leaves it alone.
 */
export function RevealLines({ as: Tag = "h2", id, className, children }: { as?: "h2" | "p"; id?: string; className?: string; children: string }) {
  const ref = React.useRef<HTMLElement>(null);

  React.useEffect(() => {
    const el = ref.current;
    if (!el || !motionAllowed()) return;
    const text = children;
    let width = 0;
    let shown = false;
    let cancelled = false;

    const split = () => {
      width = el.clientWidth;
      // Reserve the height the plain headline takes, so the text below never moves while the lines are rebuilt or
      // slide in.
      el.style.minHeight = "";
      el.textContent = text;
      el.style.minHeight = `${el.offsetHeight}px`;
      el.textContent = "";
      const words = text.split(/\s+/).filter(Boolean);
      const spans = words.map((w, i) => {
        const s = document.createElement("span");
        s.textContent = i < words.length - 1 ? `${w} ` : w;
        el.appendChild(s);
        return s;
      });
      const lines: string[][] = [];
      let top = Number.NaN;
      spans.forEach((s, i) => {
        if (s.offsetTop !== top) {
          lines.push([]);
          top = s.offsetTop;
        }
        lines[lines.length - 1].push(words[i]);
      });
      el.textContent = "";
      lines.forEach((ws, i) => {
        const mask = document.createElement("span");
        mask.className = styles.mask;
        const line = document.createElement("span");
        line.className = styles.line;
        line.style.transitionDelay = `${i * MOTION.lineReveal.stagger}ms`;
        line.style.setProperty("--i", String(i));
        line.textContent = ws.join(" ");
        mask.appendChild(line);
        // Keep a space between lines so the text (and what screen readers announce) never joins two words.
        if (i > 0) el.appendChild(document.createTextNode(" "));
        el.appendChild(mask);
      });
    };

    let io: IntersectionObserver | null = null;
    let ro: ResizeObserver | null = null;
    // Scroll-driven browsers: the lines are tied to the scroll position (sections.module.css), so splitting is all
    // that is needed, even for a headline already on screen (it shows the state that matches where it is).
    const scrub = CSS.supports("animation-timeline: view()");
    document.fonts.ready.then(() => {
      if (cancelled) return;
      if (scrub) {
        split();
        el.dataset.reveal = "scrub";
        ro = new ResizeObserver(() => {
          if (el.clientWidth !== width) split();
        });
        ro.observe(el);
        return;
      }
      const r = el.getBoundingClientRect();
      if (r.top < window.innerHeight && r.bottom > 0) return; // already on screen: leave it as it is
      split();
      el.dataset.reveal = "pending";
      io = new IntersectionObserver(
        (entries) => {
          if (!entries.some((e) => e.isIntersecting)) return;
          shown = true;
          el.dataset.reveal = "shown";
          io?.disconnect();
        },
        { threshold: MOTION.lineReveal.threshold },
      );
      io.observe(el);
      ro = new ResizeObserver(() => {
        if (el.clientWidth === width) return;
        split();
        if (shown) el.dataset.reveal = "shown";
      });
      ro.observe(el);
    });

    return () => {
      cancelled = true;
      io?.disconnect();
      ro?.disconnect();
      el.textContent = text;
      el.style.minHeight = "";
      delete el.dataset.reveal;
    };
  }, [children]);

  return React.createElement(Tag, { ref, id, className }, children);
}
