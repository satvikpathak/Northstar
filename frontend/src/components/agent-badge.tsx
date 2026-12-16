/** Agent avatar and name badge, coloured from the agent registry in lib/agents.ts. */

import { agentMeta } from "@/lib/agents";
import { cn } from "@/lib/utils";

export function AgentAvatar({ agent, className }: { agent: string; className?: string }) {
  const m = agentMeta(agent);
  const Icon = m.icon;
  return (
    <span className={cn("grid size-7 shrink-0 place-items-center rounded-lg border", m.bg, m.border, m.text, className)} aria-hidden>
      <Icon className="size-3.5" />
    </span>
  );
}

export function AgentBadge({ agent, className }: { agent: string; className?: string }) {
  const m = agentMeta(agent);
  const Icon = m.icon;
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium whitespace-nowrap", m.bg, m.border, m.text, className)}>
      <Icon className="size-3" />
      {m.name}
    </span>
  );
}
