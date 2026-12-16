import { CubeCard } from "./cube-card";
import { SPECIALISTS } from "./data";
import { SectionFrame, type SectionProps } from "./section-frame";
import styles from "./sections.module.css";

/*
 * The five agents as cube cards, true to backend/app/agents/seeds/agents.yaml: the Mentor delegates to four
 * specialists; scope and plan come back as proposals that wait for the team (requires_approval=True), datasets and
 * reviews are saved for the team directly. The front says what each one does, the back what happens to its output.
 */
export function HowItWorks(props: SectionProps) {
  return (
    <SectionFrame {...props} headline="Agents propose. You decide.">
      <p className={styles.lead}>
        You talk to one Mentor. It hands specialist work to four agents, and anything that would change your project comes back as a
        proposal you accept, edit or reject.
      </p>

      <ol className={styles.agents}>
        <li>
          <CubeCard
            ink
            front={
              <>
                <span className={styles.agentNum}>01</span>
                <span className={styles.agentName}>Mentor</span>
                <span className={styles.agentDoes}>talks with your team, reads the project and delegates the work</span>
              </>
            }
            back={<p>The one agent you talk to. It hands each job to the right specialist.</p>}
          />
        </li>
        {SPECIALISTS.map((s, i) => (
          <li key={s.name}>
            <CubeCard
              front={
                <>
                  <span className={styles.agentNum}>{String(i + 2).padStart(2, "0")}</span>
                  <span className={styles.agentName}>{s.name}</span>
                  <span className={styles.agentDoes}>{s.does}</span>
                </>
              }
              back={
                <p>
                  {s.approval ? "Comes back as a proposal: nothing changes until your team accepts it." : "Saved for the team directly, with its sources."}
                </p>
              }
            />
          </li>
        ))}
      </ol>
      <p className={styles.hint}>Hover or tap a card to see what happens to its work.</p>

      <p className={styles.text}>
        Once a week a check-in reads the team&apos;s new commits, compares them with the plan and leaves one specific next step on the
        dashboard.
      </p>
    </SectionFrame>
  );
}
