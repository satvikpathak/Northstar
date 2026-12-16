"use client";

/** Admin > Usage: total cost, runs and tokens, plus a daily cost chart per agent (api.stats.usage). */

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { BarChart3 } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { AgentAvatar } from "@/components/agent-badge";
import { RoleGate } from "@/components/require-auth";
import { EmptyState, ErrorState } from "@/components/states";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { AGENT_ORDER, agentMeta } from "@/lib/agents";
import { api } from "@/lib/api";
import { qk } from "@/lib/queries";
import { formatShortDate, formatTokens, formatUsd } from "@/lib/utils";

function Kpi({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <Card className="p-4">
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      <p className="mt-1 text-2xl font-semibold tracking-tight tabular-nums">{value}</p>
      {sub && <p className="mt-0.5 text-xs text-muted-foreground">{sub}</p>}
    </Card>
  );
}

function ChartTooltip({ active, payload, label, money }: { active?: boolean; payload?: { name?: string; value?: number; color?: string }[]; label?: string; money?: boolean }) {
  if (!active || !payload?.length) return null;
  const total = payload.reduce((s, p) => s + (Number(p.value) || 0), 0);
  return (
    <div className="rounded-lg border bg-popover px-3 py-2 text-xs shadow-lg">
      <p className="mb-1 font-medium">{label}</p>
      {payload
        .filter((p) => Number(p.value) > 0)
        .map((p) => (
          <div key={p.name} className="flex items-center gap-2">
            <span className="size-2 rounded-sm" style={{ background: p.color }} />
            <span className="text-muted-foreground">{agentMeta(p.name).name}</span>
            <span className="ml-auto pl-3 font-mono tabular-nums">{money ? formatUsd(Number(p.value)) : formatTokens(Number(p.value))}</span>
          </div>
        ))}
      <div className="mt-1 flex justify-between border-t pt-1 font-medium">
        <span>Total</span>
        <span className="font-mono tabular-nums">{money ? formatUsd(total) : formatTokens(total)}</span>
      </div>
    </div>
  );
}

function UsageContent() {
  const usage = useQuery({ queryKey: qk.usage, queryFn: api.stats.usage });

  const { days, agents } = React.useMemo(() => {
    const data = usage.data;
    if (!data) return { days: [] as Record<string, number | string>[], agents: [] as string[] };
    const keys = new Set<string>([...data.by_agent.map((a) => a.agent), ...data.by_day.map((d) => d.agent)]);
    const order = AGENT_ORDER as readonly string[];
    const rank = (k: string) => (order.includes(k) ? order.indexOf(k) : order.length);
    const agentList = [...keys].sort((a, b) => rank(a) - rank(b));
    const map = new Map<string, Record<string, number | string>>();
    for (const r of data.by_day) {
      const row = map.get(r.day) ?? { day: r.day };
      row[r.agent] = (Number(row[r.agent]) || 0) + r.cost_usd;
      map.set(r.day, row);
    }
    const sorted = [...map.values()].sort((a, b) => String(a.day).localeCompare(String(b.day)));
    return { days: sorted, agents: agentList };
  }, [usage.data]);

  if (usage.isLoading) {
    return (
      <div className="grid gap-4">
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-24 rounded-xl" />
          ))}
        </div>
        <Skeleton className="h-80 rounded-xl" />
        <Skeleton className="h-64 rounded-xl" />
      </div>
    );
  }
  if (usage.isError) return <ErrorState error={usage.error} onRetry={() => usage.refetch()} title="Couldn't load usage" />;
  const data = usage.data;
  if (!data || (!data.by_agent.length && !data.by_day.length)) {
    return <EmptyState icon={BarChart3} title="No agent runs yet" description="Token and cost usage appears here once agents have run on a project." />;
  }

  const byAgent = [...data.by_agent].sort((a, b) => b.cost_usd - a.cost_usd);
  const totIn = byAgent.reduce((s, a) => s + a.input_tokens, 0);
  const totOut = byAgent.reduce((s, a) => s + a.output_tokens, 0);
  const totCost = byAgent.reduce((s, a) => s + a.cost_usd, 0);
  const totRuns = byAgent.reduce((s, a) => s + (a.runs ?? 0), 0);
  const maxTokens = Math.max(1, ...byAgent.map((a) => a.input_tokens + a.output_tokens));

  return (
    <div className="grid gap-6">
      <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
        <Kpi label="Total cost" value={formatUsd(totCost)} sub={days.length ? `${days.length} days` : undefined} />
        <Kpi label="Agent runs" value={totRuns.toLocaleString()} sub={totRuns ? `${formatUsd(totCost / totRuns)} per run` : undefined} />
        <Kpi label="Input tokens" value={formatTokens(totIn)} />
        <Kpi label="Output tokens" value={formatTokens(totOut)} />
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Cost by day</CardTitle>
          <CardDescription>Stacked by agent, in US dollars</CardDescription>
        </CardHeader>
        <CardContent>
          <div className="h-72 w-full" role="img" aria-label="Stacked bar chart of daily cost by agent">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={days} margin={{ top: 4, right: 4, left: -12, bottom: 0 }}>
                <CartesianGrid vertical={false} stroke="var(--border)" />
                <XAxis dataKey="day" tickFormatter={(d: string) => formatShortDate(d)} tick={{ fontSize: 11, fill: "var(--muted-foreground)" }} tickLine={false} axisLine={false} minTickGap={16} />
                <YAxis tickFormatter={(v: number) => `$${v.toFixed(v < 1 ? 2 : 0)}`} tick={{ fontSize: 11, fill: "var(--muted-foreground)" }} tickLine={false} axisLine={false} width={52} />
                <Tooltip cursor={{ fill: "var(--muted)", opacity: 0.6 }} content={<ChartTooltip money />} labelFormatter={(d) => formatShortDate(String(d))} />
                <Legend formatter={(v: string) => <span className="text-xs text-muted-foreground">{agentMeta(v).name}</span>} iconType="circle" iconSize={8} />
                {agents.map((a, i) => (
                  <Bar key={a} dataKey={a} stackId="cost" fill={agentMeta(a).hex} radius={i === agents.length - 1 ? [3, 3, 0, 0] : 0} maxBarSize={36} />
                ))}
              </BarChart>
            </ResponsiveContainer>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>By agent</CardTitle>
          <CardDescription>Tokens and cost for the whole period</CardDescription>
        </CardHeader>
        <CardContent className="px-2 sm:px-5">
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead>Agent</TableHead>
                <TableHead className="text-right">Runs</TableHead>
                <TableHead className="hidden w-1/3 md:table-cell">Tokens</TableHead>
                <TableHead className="text-right">Input</TableHead>
                <TableHead className="text-right">Output</TableHead>
                <TableHead className="text-right">Cost</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {byAgent.map((a) => {
                const m = agentMeta(a.agent);
                const pctIn = (a.input_tokens / maxTokens) * 100;
                const pctOut = (a.output_tokens / maxTokens) * 100;
                return (
                  <TableRow key={a.agent}>
                    <TableCell>
                      <span className="flex items-center gap-2">
                        <AgentAvatar agent={a.agent} className="size-6 rounded-md [&_svg]:size-3" />
                        <span className="font-medium whitespace-nowrap">{m.name}</span>
                      </span>
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{a.runs ?? "-"}</TableCell>
                    <TableCell className="hidden md:table-cell">
                      <div className="flex h-2 w-full overflow-hidden rounded-full bg-muted" aria-hidden>
                        <div style={{ width: `${pctIn}%`, background: m.hex }} />
                        <div style={{ width: `${pctOut}%`, background: m.hex, opacity: 0.45 }} />
                      </div>
                    </TableCell>
                    <TableCell className="text-right font-mono text-xs tabular-nums">{formatTokens(a.input_tokens)}</TableCell>
                    <TableCell className="text-right font-mono text-xs tabular-nums">{formatTokens(a.output_tokens)}</TableCell>
                    <TableCell className="text-right font-mono text-xs font-medium tabular-nums">{formatUsd(a.cost_usd)}</TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  );
}

export default function AdminUsagePage() {
  return (
    <RoleGate roles={["admin"]}>
      <UsageContent />
    </RoleGate>
  );
}
