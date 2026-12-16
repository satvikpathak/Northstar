"use client";

/** Landing gutter index: the section numbers on the left, with the current one filled. */

import * as React from "react";
import styles from "./sections.module.css";

/*
 * Desktop only: the section numbers in the left gutter, the current one filled. It appears once the sections reach
 * the middle of the screen and blends with whatever band is behind it (difference), so it reads on light and dark.
 */
export function SectionIndex({ items }: { items: { id: string; label: string }[] }) {
  const [current, setCurrent] = React.useState<string | null>(null);

  React.useEffect(() => {
    const els = items.map((it) => document.getElementById(it.id)).filter((el): el is HTMLElement => !!el);
    const inView = new Set<string>();
    const io = new IntersectionObserver(
      (es) => {
        es.forEach((e) => (e.isIntersecting ? inView.add(e.target.id) : inView.delete(e.target.id)));
        setCurrent(items.find((it) => inView.has(it.id))?.id ?? null);
      },
      { rootMargin: "-50% 0px -50% 0px" },
    );
    els.forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, [items]);

  return (
    <nav className={styles.sectionIndex} aria-label="Sections" data-visible={current ? "true" : "false"}>
      <ol>
        {items.map((it, i) => (
          <li key={it.id}>
            <a href={`#${it.id}`} aria-current={current === it.id ? "location" : undefined} tabIndex={current ? 0 : -1}>
              {String(i + 1).padStart(2, "0")}
              <span className="sr-only"> {it.label}</span>
            </a>
          </li>
        ))}
      </ol>
    </nav>
  );
}
