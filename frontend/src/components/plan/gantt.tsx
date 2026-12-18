"use client";

/** Plain-SVG Gantt chart and its legend, used by the plan tab and plan proposals. */

import * as React from "react";
import type { MilestoneStatus } from "@/lib/types";
import { addDays, cn, daysBetween, formatShortDate, parseDate, startOfToday } from "@/lib/utils";

export interface GanttItem {
  key: string;
  title: string;
  start_date: string;
  due_date: string;
  depends_on: string[];
  on_critical_path: boolean;
  effort_hours?: number;
  slack_days?: number;
  status?: MilestoneStatus;
}

const ROW = 40;
const BAR = 20;
const HEADER = 44;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

const BAR_CLASS: Record<string, string> = {
  done: "fill-emerald-500/85",
  in_progress: "fill-primary/90",
  todo: "fill-zinc-400/70 dark:fill-zinc-500/70",
  proposed: "fill-sky-500/80",
};

export function GanttLegend({ showStatus = true }: { showStatus?: boolean }) {
  const dot = (cls: string, label: string) => (
    <span className="inline-flex items-center gap-1.5">
      <span className={cn("h-2.5 w-4 rounded-sm", cls)} aria-hidden />
      {label}
    </span>
  );
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[11px] text-muted-foreground">
      {showStatus ? (
        <>
          {dot("bg-emerald-500/85", "Done")}
          {dot("bg-primary/90", "In progress")}
          {dot("bg-zinc-400/70", "To do")}
        </>
      ) : (
        dot("bg-sky-500/80", "Proposed")
      )}
      <span className="inline-flex items-center gap-1.5">
        <span className="h-2.5 w-4 rounded-sm border-2 border-red-500" aria-hidden />
        Critical path
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="h-3 w-0 border-l-2 border-dashed border-primary" aria-hidden />
        Today
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="h-3 w-0 border-l-2 border-red-500" aria-hidden />
        Deadline
      </span>
    </div>
  );
}

/** Plain-SVG Gantt chart: week grid, critical path, dependency arrows, today and deadline lines. */
export function Gantt({
  items,
  deadline,
  projectStart,
  proposed,
  className,
  pxPerDay: pxProp,
}: {
  items: GanttItem[];
  deadline?: string;
  projectStart?: string;
  proposed?: boolean;
  className?: string;
  pxPerDay?: number;
}) {
  const uid = React.useId().replace(/:/g, "");
  const [hover, setHover] = React.useState<{ item: GanttItem; x: number; y: number } | null>(null);
  // On a narrow screen the timeline scrolls sideways: a fade and a "Scroll" hint at the edge say there is more.
  const scroller = React.useRef<HTMLDivElement>(null);
  const [more, setMore] = React.useState(false);
  const measureMore = React.useCallback(() => {
    const s = scroller.current;
    if (s) setMore(s.scrollWidth - s.clientWidth - s.scrollLeft > 8);
  }, []);
  React.useEffect(() => {
    const s = scroller.current;
    if (!s) return;
    measureMore();
    // The box and its content: a replan changes the timeline's width without resizing the scroller.
    const ro = new ResizeObserver(measureMore);
    ro.observe(s);
    for (const c of Array.from(s.children)) ro.observe(c);
    return () => ro.disconnect();
  }, [measureMore, items]); // new items (a replan) can change the timeline width without resizing the scroller
  const rows = React.useMemo(() => [...items].sort((a, b) => a.start_date.localeCompare(b.start_date) || a.key.localeCompare(b.key)), [items]);
  if (!rows.length) return null;

  const today = startOfToday();
  const starts = rows.map((r) => parseDate(r.start_date).getTime());
  const ends = rows.map((r) => parseDate(r.due_date).getTime());
  if (projectStart) starts.push(parseDate(projectStart).getTime());
  if (deadline) ends.push(parseDate(deadline).getTime());
  let min = new Date(Math.min(...starts));
  const max = addDays(new Date(Math.max(...ends)), 6);
  min = addDays(min, -3);
  const days = Math.max(14, daysBetween(min, max));
  const pxPerDay = pxProp ?? (days > 200 ? 5 : days > 120 ? 7 : 9);
  const width = days * pxPerDay;
  const height = HEADER + rows.length * ROW + 8;
  const x = (iso: string | Date) => daysBetween(min, typeof iso === "string" ? parseDate(iso) : iso) * pxPerDay;
  const index = new Map(rows.map((r, i) => [r.key, i]));
  const rowY = (i: number) => HEADER + i * ROW;

  // Week ticks on Mondays, month labels on the 1st (or first visible day).
  const weeks: Date[] = [];
  const monthStarts: Date[] = [];
  for (let i = 0; i <= days; i++) {
    const d = addDays(min, i);
    if (d.getDay() === 1) weeks.push(d);
    if (d.getDate() === 1 || i === 0) monthStarts.push(d);
  }
  // A label needs ~60 px ("Oct 2026"). Drop any month start that sits closer than that to the label before it, and
  // the first-visible-day label when the next month starts within that distance; the first label shown carries the year.
  const LABEL_GAP = 60;
  const months: { d: Date; label: string }[] = [];
  monthStarts.forEach((d, i) => {
    const next = monthStarts[i + 1];
    if (i === 0 && d.getDate() !== 1 && next && x(next) - x(d) < LABEL_GAP) return;
    const prev = months[months.length - 1];
    if (prev && x(d) - x(prev.d) < LABEL_GAP) return;
    months.push({ d, label: `${MONTHS[d.getMonth()]}${d.getMonth() === 0 || !prev ? ` ${d.getFullYear()}` : ""}` });
  });

  const todayX = today >= min && today <= max ? x(today) : null;
  // Bars end at the end of their due day, so the deadline line marks the end of the deadline day too.
  const deadlineX = deadline ? x(deadline) + pxPerDay : null;

  return (
    <div className={cn("relative overflow-hidden rounded-xl border bg-card", className)}>
      <div
        aria-hidden
        className={cn(
          "pointer-events-none absolute inset-y-0 right-0 z-20 flex w-16 items-start justify-end bg-gradient-to-l from-card via-card/70 to-transparent pt-2 pr-2 transition-opacity duration-300",
          more ? "opacity-100" : "opacity-0",
        )}
      >
        <span className="rounded-full border bg-card px-2 py-0.5 text-[10px] font-medium text-muted-foreground shadow-sm">Scroll →</span>
      </div>
      <div ref={scroller} onScroll={measureMore} className="flex overflow-x-auto scrollbar-thin">
        {/* Sticky label column */}
        <div className="sticky left-0 z-10 w-36 shrink-0 border-r bg-card sm:w-56">
          <div style={{ height: HEADER }} className="flex items-end border-b px-3 pb-1.5 text-[11px] font-medium text-muted-foreground">
            Milestone
          </div>
          {rows.map((r) => (
            <div key={r.key} style={{ height: ROW }} className="flex items-center gap-2 border-b border-border/50 px-3 last:border-0">
              <span className={cn("font-mono text-[10px] font-semibold", r.on_critical_path ? "text-red-500" : "text-muted-foreground")}>{r.key}</span>
              <span className="truncate text-xs" title={r.title}>
                {r.title}
              </span>
            </div>
          ))}
        </div>
        <div className="relative shrink-0" style={{ width }}>
          <svg width={width} height={height} role="img" aria-label={`Gantt chart with ${rows.length} milestones`} className="block">
            <defs>
              <marker id={`arrow-${uid}`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M0,0 L8,4 L0,8 z" className="fill-muted-foreground" />
              </marker>
              <pattern id={`hatch-${uid}`} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                <line x1="0" y1="0" x2="0" y2="6" className="stroke-red-500/10" strokeWidth="6" />
              </pattern>
            </defs>
            {/* Row stripes */}
            {rows.map((r, i) => (
              <rect key={r.key} x={0} y={rowY(i)} width={width} height={ROW} className={i % 2 ? "fill-muted/30" : "fill-transparent"} />
            ))}
            {/* Past the deadline */}
            {deadlineX !== null && deadlineX < width && <rect x={deadlineX} y={HEADER} width={width - deadlineX} height={height - HEADER} fill={`url(#hatch-${uid})`} />}
            {/* Header */}
            <line x1={0} x2={width} y1={HEADER - 0.5} y2={HEADER - 0.5} className="stroke-border" />
            {monthStarts.map((d, i) => i > 0 && <line key={i} x1={x(d)} x2={x(d)} y1={0} y2={HEADER} className="stroke-border" />)}
            {months.map((m, i) => (
              <g key={i}>
                <text x={x(m.d) + 6} y={16} className="fill-foreground text-[11px] font-medium">
                  {m.label}
                </text>
              </g>
            ))}
            {weeks.map((w, i) => (
              <g key={i}>
                <line x1={x(w)} x2={x(w)} y1={HEADER - 14} y2={height} className="stroke-border/60" strokeDasharray="2 3" />
                {pxPerDay * 7 >= 34 && (
                  <text x={x(w) + 3} y={HEADER - 5} className="fill-muted-foreground text-[9px] tabular-nums">
                    {w.getDate()}
                  </text>
                )}
              </g>
            ))}
            {/* Dependency arrows */}
            {rows.flatMap((r, i) =>
              r.depends_on
                .filter((k) => index.has(k))
                .map((k) => {
                  const j = index.get(k)!;
                  const p = rows[j];
                  const x1 = x(p.due_date) + pxPerDay;
                  const y1 = rowY(j) + ROW / 2;
                  const x2 = x(r.start_date) - 1;
                  const y2 = rowY(i) + ROW / 2;
                  const crit = p.on_critical_path && r.on_critical_path;
                  const d =
                    x2 - x1 >= 12
                      ? `M${x1},${y1} H${x1 + 6} V${y2} H${x2}`
                      : `M${x1},${y1} H${x1 + 6} V${y2 + (y2 > y1 ? -ROW / 2 : ROW / 2)} H${x2 - 8} V${y2} H${x2}`;
                  return (
                    <path
                      key={`${k}-${r.key}`}
                      d={d}
                      fill="none"
                      strokeWidth={crit ? 1.5 : 1}
                      className={crit ? "stroke-red-500/70" : "stroke-muted-foreground/50"}
                      markerEnd={`url(#arrow-${uid})`}
                    />
                  );
                }),
            )}
            {/* Bars */}
            {rows.map((r, i) => {
              const bx = x(r.start_date);
              const bw = Math.max(pxPerDay, x(r.due_date) - bx + pxPerDay);
              const by = rowY(i) + (ROW - BAR) / 2;
              const status = proposed ? "proposed" : (r.status ?? "todo");
              const label = `${r.key} ${r.title}: ${formatShortDate(r.start_date)} to ${formatShortDate(r.due_date)}${r.on_critical_path ? ", on critical path" : ""}`;
              return (
                <g
                  key={r.key}
                  tabIndex={0}
                  role="img"
                  aria-label={label}
                  className="cursor-default outline-none [&:focus-visible>rect:first-of-type]:stroke-ring"
                  onMouseEnter={() => setHover({ item: r, x: bx + bw / 2, y: by })}
                  onMouseLeave={() => setHover(null)}
                  onFocus={() => setHover({ item: r, x: bx + bw / 2, y: by })}
                  onBlur={() => setHover(null)}
                >
                  <rect
                    x={bx}
                    y={by}
                    width={bw}
                    height={BAR}
                    rx={5}
                    className={cn(BAR_CLASS[status] ?? BAR_CLASS.todo, r.on_critical_path ? "stroke-red-500" : "stroke-transparent")}
                    strokeWidth={2}
                  />
                  {status === "in_progress" && <rect x={bx} y={by + BAR - 3} width={bw * 0.4} height={3} rx={1.5} className="fill-primary-foreground/60" />}
                  {!!r.slack_days && r.slack_days > 0 && (
                    <line
                      x1={bx + bw + 2}
                      x2={bx + bw + r.slack_days * pxPerDay}
                      y1={by + BAR / 2}
                      y2={by + BAR / 2}
                      className="stroke-muted-foreground/40"
                      strokeDasharray="2 2"
                      strokeWidth={2}
                    />
                  )}
                  {bw > 54 && (
                    <text
                      x={bx + 7}
                      y={by + BAR / 2 + 3.5}
                      className={cn(
                        "pointer-events-none text-[10px] font-semibold",
                        // Label colour per bar so it keeps contrast in both themes (the in-progress bar is the
                        // foreground colour, light in dark mode).
                        status === "in_progress" ? "fill-primary-foreground" : status === "todo" ? "fill-foreground" : "fill-white",
                      )}
                    >
                      {r.key}
                    </text>
                  )}
                </g>
              );
            })}
            {/* Today + deadline */}
            {todayX !== null && (
              <g>
                <line x1={todayX} x2={todayX} y1={22} y2={height} className="stroke-primary" strokeWidth={1.5} strokeDasharray="4 3" />
                <rect x={todayX - 19} y={20} width={38} height={14} rx={7} className="fill-primary" />
                <text x={todayX} y={30} textAnchor="middle" className="fill-primary-foreground text-[9px] font-semibold">
                  Today
                </text>
              </g>
            )}
            {deadlineX !== null && (
              <g>
                <line x1={deadlineX} x2={deadlineX} y1={22} y2={height} className="stroke-red-500" strokeWidth={1.5} />
                <rect x={deadlineX - 26} y={20} width={52} height={14} rx={7} className="fill-red-500" />
                <text x={deadlineX} y={30} textAnchor="middle" className="fill-white text-[9px] font-semibold">
                  Deadline
                </text>
              </g>
            )}
          </svg>
          {hover && (
            <div
              role="tooltip"
              className={cn(
                "pointer-events-none absolute z-20 w-56 -translate-x-1/2 rounded-lg border bg-popover p-2.5 text-xs text-popover-foreground shadow-lg",
                hover.y >= HEADER + ROW * 2 && "-translate-y-full",
              )}
              style={{
                left: Math.min(Math.max(hover.x, 112), width - 112),
                top: hover.y >= HEADER + ROW * 2 ? hover.y - 6 : hover.y + BAR + 6,
              }}
            >
              <p className="font-medium">
                <span className="mr-1 font-mono text-muted-foreground">{hover.item.key}</span>
                {hover.item.title}
              </p>
              <p className="mt-1 text-muted-foreground">
                {formatShortDate(hover.item.start_date)} → {formatShortDate(hover.item.due_date)} ·{" "}
                {daysBetween(parseDate(hover.item.start_date), parseDate(hover.item.due_date)) + 1} days
              </p>
              <p className="mt-0.5 text-muted-foreground">
                {hover.item.effort_hours ? `${hover.item.effort_hours} h effort` : ""}
                {hover.item.effort_hours && hover.item.slack_days !== undefined ? " · " : ""}
                {hover.item.slack_days !== undefined ? `${hover.item.slack_days}d slack` : ""}
              </p>
              {hover.item.on_critical_path && <p className="mt-1 font-medium text-red-500">On the critical path</p>}
              {hover.item.depends_on.length > 0 && <p className="mt-0.5 text-muted-foreground">After {hover.item.depends_on.join(", ")}</p>}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
