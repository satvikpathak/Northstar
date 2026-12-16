/** Small LCS diff helpers and the text and list diff views used to compare scopes. */

import { cn } from "@/lib/utils";

export type DiffOp<T> = { type: "same" | "add" | "del"; value: T };

/** LCS-based sequence diff; inputs are small (scope lists, sentences). */
export function diffSeq<T>(a: T[], b: T[], eq: (x: T, y: T) => boolean = (x, y) => x === y): DiffOp<T>[] {
  const n = a.length;
  const m = b.length;
  const dp: number[][] = Array.from({ length: n + 1 }, () => new Array<number>(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i--)
    for (let j = m - 1; j >= 0; j--) dp[i][j] = eq(a[i], b[j]) ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
  const out: DiffOp<T>[] = [];
  let i = 0;
  let j = 0;
  while (i < n && j < m) {
    if (eq(a[i], b[j])) {
      out.push({ type: "same", value: a[i] });
      i++;
      j++;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) out.push({ type: "del", value: a[i++] });
    else out.push({ type: "add", value: b[j++] });
  }
  while (i < n) out.push({ type: "del", value: a[i++] });
  while (j < m) out.push({ type: "add", value: b[j++] });
  return out;
}

const norm = (s: string) => s.trim().replace(/\s+/g, " ").toLowerCase();

/** Inline word-level diff of two texts. */
export function TextDiff({ before, after, className }: { before: string; after: string; className?: string }) {
  const ops = diffSeq(before.split(/(\s+)/).filter(Boolean), after.split(/(\s+)/).filter(Boolean));
  return (
    <p className={cn("text-sm leading-relaxed", className)}>
      {ops.map((op, i) =>
        op.type === "same" ? (
          <span key={i}>{op.value}</span>
        ) : op.type === "add" ? (
          <ins key={i} className="rounded-sm bg-emerald-500/15 text-emerald-800 no-underline dark:text-emerald-300">
            {op.value}
          </ins>
        ) : (
          <del key={i} className="rounded-sm bg-red-500/12 text-red-700 line-through decoration-red-500/60 dark:text-red-400">
            {op.value}
          </del>
        ),
      )}
    </p>
  );
}

/** Item-level diff for string lists: added items green, removed red, unchanged plain. */
export function ListDiff({ before, after, className }: { before: string[]; after: string[]; className?: string }) {
  const ops = diffSeq(before, after, (x, y) => norm(x) === norm(y));
  if (!ops.length) return <p className="text-sm text-muted-foreground">None</p>;
  return (
    <ul className={cn("grid gap-1", className)}>
      {ops.map((op, i) => (
        <li
          key={i}
          className={cn(
            "flex gap-2 rounded-md px-2 py-1 text-sm",
            op.type === "add" && "bg-emerald-500/10 text-emerald-800 dark:text-emerald-300",
            op.type === "del" && "bg-red-500/10 text-red-700 line-through decoration-red-500/50 dark:text-red-400",
          )}
        >
          <span aria-hidden className="w-3 shrink-0 font-mono text-xs leading-5 opacity-70">
            {op.type === "add" ? "+" : op.type === "del" ? "-" : "·"}
          </span>
          <span className="sr-only">{op.type === "add" ? "Added: " : op.type === "del" ? "Removed: " : ""}</span>
          <span>{op.value}</span>
        </li>
      ))}
    </ul>
  );
}

export function listChanged(a: string[], b: string[]): boolean {
  return a.length !== b.length || a.some((x, i) => norm(x) !== norm(b[i] ?? ""));
}
