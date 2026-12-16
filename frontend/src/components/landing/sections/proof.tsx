import { PROOF } from "./data";
import { DotField } from "./dot-field";
import { ProofNumbers } from "./proof-numbers";
import { SectionFrame, type SectionProps } from "./section-frame";
import styles from "./sections.module.css";

export function Proof(props: SectionProps) {
  return (
    <SectionFrame {...props} headline="Built to be checked." backdrop={<DotField />}>
      <ProofNumbers items={PROOF} />
      <p className={styles.note}>Counted from the repository on 16 December 2026. Hover, tap or tab to a number to see how.</p>
    </SectionFrame>
  );
}
