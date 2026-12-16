/** Landing section: how it works, one card per agent (AgentCards). */

import { AgentCards } from "./agent-cards";
import { SectionFrame, type SectionProps } from "./section-frame";
import styles from "./sections.module.css";

/*
 * The agents, from the server's agent config: the Mentor delegates to the specialists; scope and plan come back as
 * proposals that wait for the team, datasets and reviews are saved for the team directly.
 */
export function HowItWorks(props: SectionProps) {
  return (
    <SectionFrame {...props} headline="Agents propose. You decide.">
      <p className={styles.lead}>
        You talk to one Mentor. It hands specialist work to the other agents, and anything that would change your project comes back
        as a proposal you accept, edit or reject.
      </p>

      <AgentCards />

      <p className={styles.text}>
        Once a week a check-in reads the team&apos;s new commits, compares them with the plan and leaves one specific next step on the
        dashboard.
      </p>
    </SectionFrame>
  );
}
