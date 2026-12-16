/** Landing page: the particle hero, then the sections listed in components/landing/sections/index.ts. */

import { LandingHero, type HeroNavItem } from "@/components/landing/landing-hero";
import { GITHUB_URL, LANDING_SECTIONS, LandingFooter, SectionIndex } from "@/components/landing/sections";
import styles from "@/components/landing/sections/sections.module.css";

const NAV: HeroNavItem[] = [
  { label: "How it works", href: "#how", match: "how" },
  { label: "Proof", href: "#proof", match: "proof" },
  { label: "Docs", href: `${GITHUB_URL}/blob/main/docs/ARCHITECTURE.md`, external: true },
  { label: "GitHub", href: GITHUB_URL, external: true },
];

export default function LandingPage() {
  return (
    <div className={styles.page}>
      <LandingHero nav={NAV} />
      <main className={styles.main}>
        <SectionIndex items={LANDING_SECTIONS.map(({ id, label }) => ({ id, label }))} />
        {LANDING_SECTIONS.map(({ id, label, surface, Component }, i) => (
          <Component key={id} id={id} index={i + 1} label={label} surface={surface} />
        ))}
        <LandingFooter />
      </main>
    </div>
  );
}
