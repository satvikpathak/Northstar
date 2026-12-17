/** Landing page footer with the GitHub link. */

import { GITHUB_URL } from "./data";
import styles from "./sections.module.css";

export function LandingFooter() {
  return (
    <footer className={styles.footer}>
      <p>Northstar · academic project, Neural Networks &amp; Deep Learning (P29).</p>
      <p>
        <a href={GITHUB_URL} target="_blank" rel="noreferrer" className={styles.link}>
          Source
        </a>
      </p>
    </footer>
  );
}
