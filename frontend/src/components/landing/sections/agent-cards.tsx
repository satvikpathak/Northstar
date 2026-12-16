"use client";

/** How it works cards: one flip card per agent, from GET /api/public/agents (usePublicAgents). */

import { usePublicAgents } from "@/lib/public";
import { CubeCard } from "./cube-card";
import styles from "./sections.module.css";

/*
 * The agents as cube cards, read from GET /api/public/agents (agent config on the server). The front says what each
 * one is, the back what it does for you, plus a sentence about a recent real run when there is one.
 */
export function AgentCards() {
  const q = usePublicAgents();
  if (q.isError) return <p className={styles.text}>The agent list could not be loaded right now.</p>;
  const agents = q.data?.agents;
  if (!agents) {
    // Same boxes while loading, so nothing below moves when the list arrives.
    return (
      <ol className={styles.agents} aria-busy="true" aria-label="Loading the agents">
        {Array.from({ length: 5 }, (_, i) => (
          <li key={i} className={styles.agentPlaceholder} />
        ))}
      </ol>
    );
  }
  return (
    <ol className={styles.agents}>
      {agents.map((a, i) => (
        <li key={a.key}>
          <CubeCard
            label={a.name}
            front={
              <>
                <span className={styles.agentNum}>{String(i + 1).padStart(2, "0")}</span>
                <span className={styles.agentName}>{a.name}</span>
                <span className={styles.agentDoes}>{a.tagline}</span>
              </>
            }
            back={
              <p>
                {a.does}
                {a.example && <span className={styles.backExample}>{a.example}</span>}
              </p>
            }
          />
        </li>
      ))}
    </ol>
  );
}
