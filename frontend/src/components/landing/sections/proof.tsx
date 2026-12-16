import { PROOF } from "./data";
import { SectionFrame, type SectionProps } from "./section-frame";
import styles from "./sections.module.css";

export function Proof(props: SectionProps) {
  return (
    <SectionFrame {...props} headline="Built to be checked.">
      <ul className={styles.numbers}>
        {PROOF.map((p) => (
          <li key={p.label}>
            <span className={styles.number}>{p.value}</span>
            <span className={styles.numberLabel}>{p.label}</span>
            <span className={styles.numberSource}>{p.source}</span>
          </li>
        ))}
      </ul>
      <p className={styles.note}>Counted from the repository on 16 December 2026.</p>
    </SectionFrame>
  );
}
