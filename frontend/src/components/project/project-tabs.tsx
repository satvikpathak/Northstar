"use client";

/** Tab bar of a project (Overview, Mentor, Scope, Datasets, Plan, Reviews, Activity) with count badges. */

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Activity, Bot, CalendarRange, ClipboardCheck, Database, LayoutDashboard, Target } from "lucide-react";
import { cn } from "@/lib/utils";

const TABS = [
  { seg: "", label: "Overview", icon: LayoutDashboard },
  { seg: "mentor", label: "Mentor", icon: Bot },
  { seg: "scope", label: "Scope", icon: Target },
  { seg: "datasets", label: "Datasets & Literature", icon: Database },
  { seg: "plan", label: "Plan", icon: CalendarRange },
  { seg: "reviews", label: "Reviews", icon: ClipboardCheck },
  { seg: "activity", label: "Activity", icon: Activity },
];

export function ProjectTabs({ projectId, badges }: { projectId: string; badges?: Partial<Record<string, number>> }) {
  const pathname = usePathname();
  const base = `/projects/${projectId}`;
  const ref = React.useRef<HTMLElement>(null);
  const [edges, setEdges] = React.useState({ left: false, right: false });
  // The underline slides between tabs (transform only) instead of jumping.
  const [bar, setBar] = React.useState<{ x: number; w: number } | null>(null);

  const measure = React.useCallback(() => {
    const el = ref.current;
    if (!el) return;
    const left = el.scrollLeft > 1;
    const right = el.scrollLeft + el.clientWidth < el.scrollWidth - 1;
    setEdges((e) => (e.left === left && e.right === right ? e : { left, right }));
  }, []);

  // Keep the current tab in view (horizontally only, so the page itself never jumps). Re-run while the tabs change size
  // (web font swap, badge counts arriving) so the centring uses the final widths.
  React.useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const centre = () => {
      const cur = el.querySelector<HTMLElement>('[aria-current="page"]');
      setBar((b) => (cur ? (b && b.x === cur.offsetLeft && b.w === cur.offsetWidth ? b : { x: cur.offsetLeft, w: cur.offsetWidth }) : null));
      if (cur) {
        const c = cur.getBoundingClientRect();
        const n = el.getBoundingClientRect();
        el.scrollLeft = Math.max(0, el.scrollLeft + c.left - n.left - (el.clientWidth - c.width) / 2);
      }
      measure();
    };
    centre();
    const ro = new ResizeObserver(centre);
    ro.observe(el);
    for (const c of Array.from(el.children)) ro.observe(c);
    return () => ro.disconnect();
  }, [pathname, measure]);

  // Fade whichever edge still has tabs past it.
  const fade = `linear-gradient(to right, ${edges.left ? "transparent" : "#000"} 0, #000 ${edges.left ? "32px" : "0"}, #000 calc(100% - ${edges.right ? "32px" : "0px"}), ${edges.right ? "transparent" : "#000"} 100%)`;
  return (
    <nav
      ref={ref}
      onScroll={measure}
      aria-label="Project sections"
      className="relative -mb-px flex h-11 shrink-0 gap-1 overflow-x-auto overflow-y-hidden [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
      style={{ maskImage: fade, WebkitMaskImage: fade }}
    >
      {bar && (
        <span
          aria-hidden
          className="pointer-events-none absolute bottom-0 left-0 h-0.5 w-px origin-left bg-primary transition-transform duration-500 ease-[cubic-bezier(0.16,1,0.3,1)] motion-reduce:transition-none"
          style={{ transform: `translateX(${bar.x}px) scaleX(${bar.w})` }}
        />
      )}
      {TABS.map((t) => {
        const href = t.seg ? `${base}/${t.seg}` : base;
        const active = t.seg ? pathname === href || pathname.startsWith(`${href}/`) : pathname === base;
        const Icon = t.icon;
        const count = badges?.[t.seg || "overview"];
        return (
          <Link prefetch={false}
            key={t.seg}
            href={href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "flex h-11 shrink-0 items-center gap-1.5 border-b-2 border-transparent px-2.5 text-[13px] font-medium text-muted-foreground transition-colors outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset",
              active && "text-foreground",
              // Before the slider has measured (first paint), the active tab draws its own underline.
              active && !bar && "border-primary",
            )}
          >
            {/* A count takes the icon's place (same 14 px slot), so it never widens the tab or covers anything. */}
            {count ? (
              <span className="grid size-3.5 place-items-center rounded-full bg-foreground text-[9px] leading-none font-semibold text-background tabular-nums" title={`${count} new`}>
                {count > 9 ? "9+" : count}
                <span className="sr-only"> new</span>
              </span>
            ) : (
              <Icon className="size-3.5" />
            )}
            {t.label}
          </Link>
        );
      })}
    </nav>
  );
}
