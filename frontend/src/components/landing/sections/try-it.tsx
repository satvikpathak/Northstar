/** Landing closing section: links to register, try the demo or sign in. */

import Link from "next/link";
import { TryDemo } from "../try-demo";
import { SectionFrame, type SectionProps } from "./section-frame";
import styles from "./sections.module.css";

export function TryIt(props: SectionProps) {
  return (
    <SectionFrame {...props} headline="Bring a rough idea.">
      <p className={styles.lead}>Create an account, describe your project in a sentence, and the Mentor takes it from there.</p>
      <div className={styles.actions}>
        <Link prefetch={false} href="/register" className={styles.primary}>
          Start a project
        </Link>
        <TryDemo className={styles.link} />
        <Link prefetch={false} href="/login" className={styles.link}>
          Sign in
        </Link>
      </div>
    </SectionFrame>
  );
}
