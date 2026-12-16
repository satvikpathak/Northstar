import type * as React from "react";
import { RevealLines } from "./reveal-lines";
import styles from "./sections.module.css";

export interface SectionProps {
  id: string;
  /** 1-based position in the registry; sections number themselves. */
  index: number;
  label: string;
}

/** The frame every landing section shares: a quiet numbered label, one big headline, then the section's content. */
export function SectionFrame({ id, index, label, headline, children }: SectionProps & { headline: string; children?: React.ReactNode }) {
  return (
    <section id={id} className={styles.section} aria-labelledby={`${id}-title`}>
      <p className={styles.label}>
        <span className={styles.index}>{String(index).padStart(2, "0")}</span>
        {label}
      </p>
      <div className={styles.body}>
        <RevealLines as="h2" id={`${id}-title`} className={styles.headline}>
          {headline}
        </RevealLines>
        {children}
      </div>
    </section>
  );
}
