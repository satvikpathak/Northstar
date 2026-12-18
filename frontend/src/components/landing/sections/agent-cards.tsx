"use client";

/** How it works cards: one flip card per agent, from GET /api/public/agents (usePublicAgents), built by the agents. */

import * as React from "react";
import { agentMeta } from "@/lib/agents";
import { motionAllowed } from "@/lib/motion/config";
import { usePublicAgents } from "@/lib/public";
import { CubeCard } from "./cube-card";
import styles from "./sections.module.css";

/**
 * Arms the agent swarm (agent-swarm.ts) for the card list: only with motion allowed and while the list is still below
 * the fold, so cards already on screen never go faint. The swarm's code loads when the list comes within a screen of
 * the viewport and starts when a third of it is visible.
 */
function useAgentSwarm(list: React.RefObject<HTMLOListElement | null>, agents: { key: string; name: string }[] | undefined) {
  React.useEffect(() => {
    const ol = list.current;
    if (!ol || !agents?.length || !motionAllowed()) return;
    if (ol.getBoundingClientRect().top < window.innerHeight) return;
    ol.dataset.build = "wait";
    let stop: (() => void) | null = null;
    let cancelled = false;
    const load = import("./agent-swarm");
    load.catch(() => undefined);
    const io = new IntersectionObserver(
      (es) => {
        if (!es.some((e) => e.isIntersecting)) return;
        io.disconnect();
        load.then(
          ({ runAgentSwarm }) => {
            if (!cancelled) stop = runAgentSwarm(ol, agents.map((a) => ({ name: a.name, color: agentMeta(a.key).hex })));
          },
          () => {
            ol.dataset.build = "done";
          },
        );
      },
      { threshold: 0.2 },
    );
    io.observe(ol);
    return () => {
      cancelled = true;
      io.disconnect();
      stop?.();
      ol.dataset.build = "done";
    };
  }, [list, agents]);
}

/*
 * The agents as cube cards, read from GET /api/public/agents (agent config on the server). The front says what each
 * one is, the back what it does for you, plus a sentence about a recent real run when there is one.
 */
export function AgentCards() {
  const q = usePublicAgents();
  const listRef = React.useRef<HTMLOListElement>(null);
  useAgentSwarm(listRef, q.data?.agents);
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
    <ol ref={listRef} className={styles.agents}>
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
