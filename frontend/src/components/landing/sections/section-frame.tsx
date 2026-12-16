/** Shared wrapper of a landing section: band colour, section number and revealed headline. */

import type * as React from "react";
import { RevealLines } from "./reveal-lines";
import styles from "./sections.module.css";

/** Band colour of a section: the page surface, a quieter grey, or inverted (black band in light, white in dark). */
export type SectionSurface = "base" | "muted" | "invert";

export interface SectionProps {
  id: string;
  /** 1-based position in the registry; sections number themselves. */
  index: number;
  label: string;
  surface: SectionSurface;
}

/**
 * The frame every landing section shares: a full-bleed band, then a header block (a big outlined section number,
 * the label and one headline) with a lot of space above it, so every section break is obvious. `backdrop` sits
 * behind the content (the dot field on the dark band).
 */
export function SectionFrame({
  id,
  index,
  label,
  surface,
  headline,
  backdrop,
  children,
}: SectionProps & { headline: string; backdrop?: React.ReactNode; children?: React.ReactNode }) {
  const n = String(index).padStart(2, "0");
  return (
    <section id={id} className={styles.section} data-surface={surface} aria-labelledby={`${id}-title`}>
      {backdrop}
      <div className={styles.inner}>
        <header className={styles.head}>
          <div className={styles.headTop}>
            <span className={styles.bigNum} aria-hidden>
              {n}
            </span>
            <p className={styles.label}>
              <span className="sr-only">{n} </span>
              {label}
            </p>
          </div>
          <RevealLines as="h2" id={`${id}-title`} className={styles.headline}>
            {headline}
          </RevealLines>
        </header>
        <div className={styles.body}>{children}</div>
      </div>
    </section>
  );
}
