/** Read-only scope document: feasibility gauge, objectives, in/out of scope, deliverables, metrics and risks. */

import { CircleCheck, CircleX, Flag, ListChecks, PackageCheck, Ruler, ShieldAlert } from "lucide-react";
import { Gauge } from "@/components/score-ring";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Risk, ScopeFields } from "@/lib/types";
import { cn } from "@/lib/utils";

export function levelVariant(level: string): "danger" | "warning" | "success" | "secondary" {
  const l = level.toLowerCase();
  if (l.startsWith("h") || l === "critical") return "danger";
  if (l.startsWith("m")) return "warning";
  if (l.startsWith("l")) return "success";
  return "secondary";
}

export function LevelChip({ level }: { level: string }) {
  return (
    <Badge variant={levelVariant(level)} className="capitalize">
      {level || "n/a"}
    </Badge>
  );
}

function List({ items, icon: Icon, tone }: { items: string[]; icon: React.ComponentType<{ className?: string }>; tone?: string }) {
  if (!items.length) return <p className="text-sm text-muted-foreground">None listed</p>;
  return (
    <ul className="grid gap-2">
      {items.map((it, i) => (
        <li key={i} className="flex gap-2 text-sm leading-relaxed">
          <Icon className={cn("mt-0.5 size-4 shrink-0", tone ?? "text-muted-foreground")} />
          <span>{it}</span>
        </li>
      ))}
    </ul>
  );
}

export function RiskTable({ risks }: { risks: Risk[] }) {
  if (!risks.length) return <p className="text-sm text-muted-foreground">No risks recorded</p>;
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Risk</TableHead>
          <TableHead>Likelihood</TableHead>
          <TableHead>Impact</TableHead>
          <TableHead className="min-w-56">Mitigation</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {risks.map((r, i) => (
          <TableRow key={i}>
            <TableCell className="min-w-44 font-medium">{r.risk}</TableCell>
            <TableCell>
              <LevelChip level={r.likelihood} />
            </TableCell>
            <TableCell>
              <LevelChip level={r.impact} />
            </TableCell>
            <TableCell className="text-muted-foreground">{r.mitigation}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

function Section({ title, icon: Icon, children, className }: { title: string; icon: React.ComponentType<{ className?: string }>; children: React.ReactNode; className?: string }) {
  return (
    <Card className={className}>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Icon className="size-4 text-muted-foreground" /> {title}
        </CardTitle>
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  );
}

/** The full scope document. */
export function ScopeDocument({ scope }: { scope: ScopeFields }) {
  return (
    <div className="grid gap-4">
      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Flag className="size-4 text-muted-foreground" /> Problem statement
            </CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-[15px] leading-relaxed">{scope.problem_statement}</p>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Feasibility</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col items-center gap-2 text-center">
            <Gauge value={scope.feasibility_score} label="out of 100" />
            {scope.feasibility_notes && <p className="text-[13px] leading-relaxed text-muted-foreground">{scope.feasibility_notes}</p>}
          </CardContent>
        </Card>
      </div>
      <Section title="Objectives" icon={ListChecks}>
        <ol className="grid gap-2">
          {scope.objectives.map((o, i) => (
            <li key={i} className="flex gap-3 text-sm leading-relaxed">
              <span className="grid size-5 shrink-0 place-items-center rounded-full bg-primary/10 text-[11px] font-semibold text-primary">{i + 1}</span>
              <span>{o}</span>
            </li>
          ))}
          {!scope.objectives.length && <p className="text-sm text-muted-foreground">No objectives yet</p>}
        </ol>
      </Section>
      <div className="grid gap-4 md:grid-cols-2">
        <Section title="In scope" icon={CircleCheck}>
          <List items={scope.in_scope} icon={CircleCheck} tone="text-emerald-500" />
        </Section>
        <Section title="Out of scope" icon={CircleX}>
          <List items={scope.out_of_scope} icon={CircleX} tone="text-muted-foreground" />
        </Section>
        <Section title="Deliverables" icon={PackageCheck}>
          <List items={scope.deliverables} icon={PackageCheck} />
        </Section>
        <Section title="Success metrics" icon={Ruler}>
          <List items={scope.success_metrics} icon={Ruler} />
        </Section>
      </div>
      <Section title="Risk matrix" icon={ShieldAlert}>
        <RiskTable risks={scope.risks} />
      </Section>
    </div>
  );
}
