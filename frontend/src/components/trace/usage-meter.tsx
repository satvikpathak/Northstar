/** Token and cost meter for an agent run. */

import { Coins } from "lucide-react";
import type { Usage } from "@/lib/trace";
import { cn, formatTokens, formatUsd } from "@/lib/utils";

export function UsageMeter({ usage, className, live }: { usage: Usage | null; className?: string; live?: boolean }) {
  const u = usage ?? { input_tokens: 0, output_tokens: 0, cost_usd: 0 };
  return (
    <div className={cn("inline-flex items-center gap-3 font-mono text-[11px] text-muted-foreground tabular-nums", className)} aria-live={live ? "polite" : undefined}>
      <span title="Input tokens">
        <span className="text-foreground">{formatTokens(u.input_tokens)}</span> in
      </span>
      <span title="Output tokens">
        <span className="text-foreground">{formatTokens(u.output_tokens)}</span> out
      </span>
      <span className="inline-flex items-center gap-1" title="Cost">
        <Coins className="size-3" />
        <span className="text-foreground">{formatUsd(u.cost_usd)}</span>
      </span>
    </div>
  );
}
