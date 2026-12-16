"use client";

/** Scope version history: the saved versions and a diff between any two. */

import * as React from "react";
import { Bot, Check, GitCompare, UserRound } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import type { ScopeVersion } from "@/lib/types";
import { cn, formatDateTime } from "@/lib/utils";
import { ScopeCompare } from "./scope-compare";

/** Version list plus a diff between any two versions. `versions` is newest first. */
export function VersionHistory({ versions }: { versions: ScopeVersion[] }) {
  const [toId, setToId] = React.useState<string>(() => String(versions[0]?.id ?? ""));
  const [fromId, setFromId] = React.useState<string>(() => String(versions[1]?.id ?? versions[0]?.id ?? ""));
  const from = versions.find((v) => String(v.id) === fromId);
  const to = versions.find((v) => String(v.id) === toId);
  const label = (v: ScopeVersion) => `v${v.version} · ${v.created_by === "user" ? "edited by you" : "agent"}`;

  return (
    <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
      <Card className="h-fit">
        <CardHeader>
          <CardTitle>Versions</CardTitle>
          <CardDescription>{versions.length} saved</CardDescription>
        </CardHeader>
        <CardContent className="px-2">
          <ol className="grid gap-0.5">
            {versions.map((v) => {
              const active = String(v.id) === toId;
              return (
                <li key={v.id}>
                  <button
                    onClick={() => {
                      setToId(String(v.id));
                      const older = versions.find((x) => x.version < v.version);
                      if (older) setFromId(String(older.id));
                    }}
                    className={cn(
                      "flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring",
                      active && "bg-accent",
                    )}
                    aria-current={active ? "true" : undefined}
                  >
                    <span className="grid size-7 shrink-0 place-items-center rounded-md border bg-card">
                      {v.created_by === "user" ? <UserRound className="size-3.5" /> : <Bot className="size-3.5 text-muted-foreground" />}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="flex items-center gap-1.5 text-sm font-medium">
                        Version {v.version}
                        {v.accepted && <Check className="size-3.5 text-emerald-500" aria-label="accepted" />}
                      </span>
                      <span className="block text-xs text-muted-foreground">
                        {v.created_by === "user" ? "User edit" : "Agent"} · {formatDateTime(v.created_at)}
                      </span>
                    </span>
                  </button>
                </li>
              );
            })}
          </ol>
        </CardContent>
      </Card>
      <Card>
        <CardHeader className="gap-3">
          <CardTitle className="flex items-center gap-2">
            <GitCompare className="size-4 text-muted-foreground" /> Compare versions
          </CardTitle>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="grid gap-1.5">
              <Label htmlFor="diff-from">From</Label>
              <Select value={fromId} onValueChange={setFromId}>
                <SelectTrigger id="diff-from">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {versions.map((v) => (
                    <SelectItem key={v.id} value={String(v.id)}>
                      {label(v)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="diff-to">To</Label>
              <Select value={toId} onValueChange={setToId}>
                <SelectTrigger id="diff-to">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {versions.map((v) => (
                    <SelectItem key={v.id} value={String(v.id)}>
                      {label(v)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>
        </CardHeader>
        <CardContent>
          {from && to ? (
            from.id === to.id ? (
              <p className="py-6 text-center text-sm text-muted-foreground">Pick two different versions to see what changed.</p>
            ) : (
              <>
                <div className="mb-1 flex flex-wrap gap-2 text-xs">
                  <Badge variant="danger">- removed</Badge>
                  <Badge variant="success">+ added</Badge>
                </div>
                <ScopeCompare before={from} after={to} />
              </>
            )
          ) : (
            <p className="py-6 text-center text-sm text-muted-foreground">Only one version so far.</p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
