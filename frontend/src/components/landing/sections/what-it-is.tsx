/** Landing section: what ProjectPilot is, in a few lines. */

import { SectionFrame, type SectionProps } from "./section-frame";
import styles from "./sections.module.css";

export function WhatItIs(props: SectionProps) {
  return (
    <SectionFrame {...props} headline="From a rough idea to a finished project.">
      <p className={styles.lead}>
        Northstar works alongside a student team for the whole project. It sharpens the scope, finds real datasets, plans against the
        deadline and reviews every submission against the faculty checklist.
      </p>
      <p className={styles.text}>Every change it suggests waits for the team to accept it. Faculty see every team&apos;s progress on one page.</p>
    </SectionFrame>
  );
}
