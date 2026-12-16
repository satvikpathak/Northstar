import { SPECIALISTS } from "./data";
import { SectionFrame, type SectionProps } from "./section-frame";
import styles from "./sections.module.css";

/*
 * The agent loop, true to the code: the Mentor delegates to four specialists; scope and plan come back as proposals
 * that wait for the team (requires_approval=True), datasets and reviews are saved for the team directly. Paths have
 * pathLength=1 so they can be drawn stroke by stroke later.
 */
const ROWS = SPECIALISTS.map((s, i) => ({ ...s, y: 60 + i * 102 }));

export function HowItWorks(props: SectionProps) {
  return (
    <SectionFrame {...props} headline="Agents propose. You decide.">
      <p className={styles.lead}>
        You talk to one Mentor. It hands specialist work to four agents, and anything that would change your project comes back as a
        proposal you accept, edit or reject.
      </p>

      <svg
        className={`${styles.diagram} ${styles.diagramWide}`}
        viewBox="0 0 1160 430"
        role="img"
        aria-label="The Mentor delegates to the Scope Refiner, Dataset Scout, Milestone Planner and Progress Reviewer. Scope and plan proposals wait for your approval; datasets and reviews are saved for the team."
      >
        {ROWS.map((r) => (
          <g key={r.name}>
            <path pathLength={1} className={styles.stroke} d={`M190 213 C 265 213, 265 ${r.y}, 340 ${r.y}`} />
            <path
              pathLength={1}
              className={r.approval ? styles.stroke : styles.strokeDashed}
              d={r.approval ? `M720 ${r.y} C 800 ${r.y}, 800 162, 880 162` : `M720 ${r.y} C 800 ${r.y}, 800 264, 880 264`}
            />
          </g>
        ))}
        <rect x={10} y={185} width={180} height={56} rx={28} className={styles.nodeInk} />
        <text x={100} y={221} textAnchor="middle" fontSize={24} className={styles.onInk}>
          Mentor
        </text>
        {ROWS.map((r) => (
          <g key={r.name}>
            <text x={354} y={r.y + 4} fontSize={25}>
              {r.name}
            </text>
            <text x={354} y={r.y + 34} fontSize={19} className={styles.muted}>
              {r.does}
            </text>
          </g>
        ))}
        <rect x={880} y={134} width={270} height={56} rx={28} className={styles.nodeInk} />
        <text x={1015} y={170} textAnchor="middle" fontSize={24} className={styles.onInk}>
          You approve
        </text>
        <rect x={880} y={236} width={270} height={56} rx={28} className={styles.node} />
        <text x={1015} y={272} textAnchor="middle" fontSize={24}>
          Saved for the team
        </text>
      </svg>

      <svg
        className={`${styles.diagram} ${styles.diagramTall}`}
        viewBox="0 0 360 470"
        role="img"
        aria-label="The Mentor delegates to four specialists. Scope and plan proposals wait for your approval; datasets and reviews are saved for the team."
      >
        <path pathLength={1} className={styles.stroke} d="M34 76 V 400" />
        {ROWS.map((r, i) => {
          const y = 124 + i * 92;
          return (
            <g key={r.name}>
              <path pathLength={1} className={styles.stroke} d={`M34 ${y} H 58`} />
              <text x={70} y={y + 6} fontSize={20}>
                {r.name}
              </text>
              <text x={70} y={y + 32} fontSize={15} className={styles.muted}>
                {r.approval ? "proposal: waits for you" : "saved for the team"}
              </text>
            </g>
          );
        })}
        <rect x={4} y={20} width={150} height={52} rx={26} className={styles.nodeInk} />
        <text x={79} y={53} textAnchor="middle" fontSize={20} className={styles.onInk}>
          Mentor
        </text>
      </svg>

      <p className={styles.text}>
        Once a week a check-in reads the team&apos;s new commits, compares them with the plan and leaves one specific next step on the
        dashboard.
      </p>
    </SectionFrame>
  );
}
