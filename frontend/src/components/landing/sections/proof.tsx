"use client";

/** Landing Proof section: live numbers from GET /api/public/stats over the dot field. */

import { usePublicStats } from "@/lib/public";
import type { PublicStats } from "@/lib/api";
import { DotField } from "./dot-field";
import { ProofNumbers } from "./proof-numbers";
import { SectionFrame, type SectionProps } from "./section-frame";
import styles from "./sections.module.css";

const DASH = "\u2013";

function items(s: PublicStats | undefined) {
  const n = (v: number | null | undefined) => (v == null ? DASH : String(v));
  const plural = (v: number, one: string, many: string) => `${v} ${v === 1 ? one : many}`;
  return [
    { key: "tests", value: n(s?.tests), label: "backend tests", source: "test functions pytest collects in the backend, run on every change" },
    {
      key: "tools",
      value: n(s?.tools),
      label: "agent tools",
      source: s ? `typed tools; ${plural(s.approval_tools, "of them stops", "of them stop")} for the team's approval` : "typed tools the agents can call",
    },
    {
      key: "checklist",
      value: n(s?.checklist_items),
      label: "checklist items",
      source: s ? `in the ${plural(s.checklists, "project checklist", "project checklists")} the Reviewer scores against` : "in the course checklists the Reviewer scores against",
    },
    { key: "runs", value: n(s?.runs_per_hour), label: "runs per hour", source: "agent runs per user, enforced by the server" },
  ].filter((it) => !(s && it.key === "tests" && s.tests == null));
}

function countedOn(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? null : d.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
}

export function Proof(props: SectionProps) {
  const q = usePublicStats();
  const date = countedOn(q.data?.tests_counted_at);
  return (
    <SectionFrame {...props} headline="Built to be checked." backdrop={<DotField />}>
      <ProofNumbers items={items(q.data)} />
      <p className={styles.note}>
        {q.isError
          ? "The numbers could not be loaded right now."
          : q.data
            ? `Counted by the running server${date ? `; tests counted on ${date}` : ""}.`
            : "\u00a0"}
      </p>
    </SectionFrame>
  );
}
