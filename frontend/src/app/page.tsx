import { LandingHero, type HeroNavItem, type HeroStat } from "@/components/landing/landing-hero";
import { AGENT_COUNT, AGENT_TOOLS, APPROVAL_GATES, GITHUB_URL, LANDING_SECTIONS, LandingFooter } from "@/components/landing/sections";
import styles from "@/components/landing/sections/sections.module.css";
import { DEMO_ACCOUNTS } from "@/lib/config";

/** Counted from the code, not typed in, so they stay true (see components/landing/sections/data.ts). */
const STATS: HeroStat[] = [
  { label: "Agents", value: AGENT_COUNT },
  { label: "Agent tools", value: AGENT_TOOLS.length },
  { label: "Approval gates", value: APPROVAL_GATES },
  { label: "Demo roles", value: DEMO_ACCOUNTS.length },
];

const NAV: HeroNavItem[] = [
  { label: "How it works", href: "#how", match: "how" },
  { label: "Proof", href: "#proof", match: "proof" },
  { label: "Docs", href: `${GITHUB_URL}/blob/main/docs/ARCHITECTURE.md`, external: true },
  { label: "GitHub", href: GITHUB_URL, external: true },
];

export default function LandingPage() {
  return (
    <div className={styles.page}>
      <LandingHero stats={STATS} nav={NAV} />
      <main className={styles.main}>
        {LANDING_SECTIONS.map(({ id, label, Component }, i) => (
          <Component key={id} id={id} index={i + 1} label={label} />
        ))}
        <LandingFooter />
      </main>
    </div>
  );
}
