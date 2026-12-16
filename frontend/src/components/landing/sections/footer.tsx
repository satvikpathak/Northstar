/** Landing page footer with the GitHub and reference links. */

import { GITHUB_URL, REFERENCE_URL } from "./data";
import styles from "./sections.module.css";

export function LandingFooter() {
  return (
    <footer className={styles.footer}>
      <p>Northstar · built by Satvik Pathak</p>
      <p>
        Landing animation inspired by{" "}
        <a href={REFERENCE_URL} target="_blank" rel="noreferrer" className={styles.link}>
          Rinkit Adhana
        </a>
        {" · "}
        <a href={GITHUB_URL} target="_blank" rel="noreferrer" className={styles.link}>
          Source
        </a>
      </p>
    </footer>
  );
}
