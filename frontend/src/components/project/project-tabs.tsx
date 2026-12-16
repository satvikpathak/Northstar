"use client";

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

  const measure = React.useCallback(() => {
    const el = ref.current;
    if (!el) return;
    const left = el.scrollLeft > 1;
    const right = el.scrollLeft + el.clientWidth < el.scrollWidth - 1;
    setEdges((e) => (e.left === left && e.right === right ? e : { left, right }));
  }, []);

  // Bring the current tab into view (horizontally only, so the page itself never jumps).
  React.useEffect(() => {
    const el = ref.current;
    const cur = el?.querySelector<HTMLElement>('[aria-current="page"]');
    if (el && cur) {
      const target = cur.offsetLeft - (el.clientWidth - cur.offsetWidth) / 2;
      el.scrollTo({ left: Math.max(0, target), behavior: "instant" as ScrollBehavior });
    }
    measure();
  }, [pathname, measure]);

  React.useEffect(() => {
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, [measure]);

  // Fade whichever edge still has tabs past it.
  const fade = `linear-gradient(to right, ${edges.left ? "transparent" : "#000"} 0, #000 ${edges.left ? "32px" : "0"}, #000 calc(100% - ${edges.right ? "32px" : "0px"}), ${edges.right ? "transparent" : "#000"} 100%)`;
  return (
    <nav
      ref={ref}
      onScroll={measure}
      aria-label="Project sections"
      className="-mb-px flex gap-1 overflow-x-auto scrollbar-thin"
      style={{ maskImage: fade, WebkitMaskImage: fade }}
    >
      {TABS.map((t) => {
        const href = t.seg ? `${base}/${t.seg}` : base;
        const active = t.seg ? pathname === href || pathname.startsWith(`${href}/`) : pathname === base;
        const Icon = t.icon;
        const count = badges?.[t.seg || "overview"];
        return (
          <Link
            key={t.seg}
            href={href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "flex h-11 shrink-0 items-center gap-1.5 border-b-2 border-transparent px-2.5 text-[13px] font-medium text-muted-foreground transition-colors outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset",
              active && "border-primary text-foreground",
            )}
          >
            <Icon className="size-3.5" />
            {t.label}
            {!!count && <span className="rounded-full bg-foreground px-1.5 text-[10px] font-semibold text-background tabular-nums">{count}</span>}
          </Link>
        );
      })}
    </nav>
  );
}
