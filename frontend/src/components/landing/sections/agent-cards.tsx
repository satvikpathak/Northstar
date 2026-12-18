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
 * the fold, so cards already on screen never go faint. The swarm's code loads at once (it is small) and starts when the
 * top of the list is a fifth of the way up the screen.
 *
 * The safety net lives here, not in the swarm, so it holds even if the swarm's code never loads or stalls: any card
 * still faint SAFETY ms after it came into view, focus inside the list, or a width change finishes everything.
 */
const SAFETY = 3400;

function useAgentSwarm(list: React.RefObject<HTMLOListElement | null>, agents: { key: string; name: string }[] | undefined) {
  React.useEffect(() => {
    const ol = list.current;
    if (!ol || !agents?.length || !motionAllowed()) return;
    if (ol.getBoundingClientRect().top < window.innerHeight) return;
    ol.dataset.build = "wait";
    let stop: (() => void) | null = null;
    let cancelled = false;
    const timers = new Set<number>();
    const width0 = window.innerWidth;

    const finish = () => {
      if (cancelled) return;
      cancelled = true;
      start.disconnect();
      watch.disconnect();
      band.disconnect();
      timers.forEach((t) => window.clearTimeout(t));
      ol.removeEventListener("focusin", finish);
      window.removeEventListener("resize", onResize);
      window.removeEventListener("beforeprint", finish);
      stop?.();
      ol.dataset.build = "done";
    };
    const onResize = () => {
      if (window.innerWidth !== width0) finish();
    };
    ol.addEventListener("focusin", finish);
    window.addEventListener("resize", onResize);
    window.addEventListener("beforeprint", finish);

    // Per card: once half of it is on screen, or it reaches the middle half of the screen (a card taller than the
    // screen), it must be built within SAFETY ms or the whole build is finished at once.
    const armed = new Set<Element>();
    const onSeen = (es: IntersectionObserverEntry[]) => {
      for (const e of es) {
        if (!e.isIntersecting || armed.has(e.target)) continue;
        armed.add(e.target);
        const li = e.target as HTMLElement;
        timers.add(window.setTimeout(() => li.dataset.built !== "true" && finish(), SAFETY));
      }
    };
    const watch = new IntersectionObserver(onSeen, { threshold: 0.5 });
    const band = new IntersectionObserver(onSeen, { rootMargin: "-25% 0px -25% 0px" });
    for (const li of ol.children) {
      watch.observe(li);
      band.observe(li);
    }

    const load = import("./agent-swarm");
    load.catch(finish);
    // Starts on the list's top edge crossing 80% of the viewport height, whatever the list's own height.
    const start = new IntersectionObserver(
      (es) => {
        if (!es.some((e) => e.isIntersecting)) return;
        start.disconnect();
        load.then(({ runAgentSwarm }) => {
          if (cancelled) return;
          try {
            stop = runAgentSwarm(ol, agents.map((a) => ({ name: a.name, color: agentMeta(a.key).hex })));
          } catch {
            finish(); // never leave the cards faint
          }
        }, finish);
      },
      { rootMargin: "0px 0px -20% 0px" },
    );
    start.observe(ol);
    return () => {
      finish();
      // A refetch can re-arm the swarm over the same keyed nodes: they start unbuilt again.
      for (const li of ol.children) if (li instanceof HTMLElement) delete li.dataset.built;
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
