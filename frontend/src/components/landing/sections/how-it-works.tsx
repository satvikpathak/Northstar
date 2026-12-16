import type * as React from "react";
import { CubeCard } from "./cube-card";
import { SPECIALISTS } from "./data";
import { SectionFrame, type SectionProps } from "./section-frame";
import styles from "./sections.module.css";

/*
 * The five agents as cube cards, true to backend/app/agents/seeds/agents.yaml: the Mentor delegates to four
 * specialists; scope and plan come back as proposals that wait for the team (requires_approval=True), datasets and
 * reviews are saved for the team directly. The front says what each one does, the back what happens to its output.
 */
/** What each specialist shows on the demo project. Scope and plan come from the traced runs in
 *  backend/app/seeds/demo_runs.py; the shortlist and the review are seeded data (backend/app/seeds/demo.py). */
const DEMO_DID: Record<(typeof SPECIALISTS)[number]["name"], React.ReactNode> = {
  "Scope Refiner": (
    <>
      <code>propose_scope</code>: a Scope v1 proposal, feasibility 78/100, waiting for the team to accept it.
    </>
  ),
  "Dataset Scout": <>The demo project&apos;s seeded shortlist: PlantVillage (fit 92/100) and PlantDoc (84/100) for crop disease detection.</>,
  "Milestone Planner": (
    <>
      <code>schedule_milestones</code>: 5 tasks that fit the deadline, critical path M1-M2-M3-M5, then <code>propose_plan</code>.
    </>
  ),
  "Progress Reviewer": <>The demo&apos;s seeded review: 72.9/100, &ldquo;Needs work&rdquo;, flagging possible near-duplicate leakage and a drop from 0.94 to 0.41 on field photos.</>,
};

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
            label="Mentor"
            front={
              <>
                <span className={styles.agentNum}>01</span>
                <span className={styles.agentName}>Mentor</span>
                <span className={styles.agentDoes}>talks with your team, reads the project and delegates the work</span>
              </>
            }
            back={
              <p>
                <span className={styles.backKicker}>In the demo</span>
                <code>delegate(&quot;scope&quot;)</code> for &ldquo;What should we focus on this week?&rdquo;; the Scope Refiner came back with a proposal.
              </p>
            }
          />
        </li>
        {SPECIALISTS.map((s, i) => (
          <li key={s.name}>
            <CubeCard
              label={s.name}
              front={
                <>
                  <span className={styles.agentNum}>{String(i + 2).padStart(2, "0")}</span>
                  <span className={styles.agentName}>{s.name}</span>
                  <span className={styles.agentDoes}>{s.does}</span>
                </>
              }
              back={
                <p>
                  <span className={styles.backKicker}>In the demo</span>
                  {DEMO_DID[s.name]}
                </p>
              }
            />
          </li>
        ))}
      </ol>
      <p className={styles.hint}>Hover, tap or tab to a card to flip it and see what that agent did in the demo.</p>

      <p className={styles.text}>
        Once a week a check-in reads the team&apos;s new commits, compares them with the plan and leaves one specific next step on the
        dashboard.
      </p>
    </SectionFrame>
  );
}
