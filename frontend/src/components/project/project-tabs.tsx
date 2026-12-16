"use client";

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
  return (
    <nav aria-label="Project sections" className="-mb-px flex gap-1 overflow-x-auto scrollbar-thin">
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
              "flex h-10 shrink-0 items-center gap-1.5 border-b-2 border-transparent px-2.5 text-[13px] font-medium text-muted-foreground transition-colors outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset",
              active && "border-primary text-foreground",
            )}
          >
            <Icon className="size-3.5" />
            {t.label}
            {!!count && <span className="rounded-full bg-primary/12 px-1.5 text-[10px] font-semibold text-primary tabular-nums">{count}</span>}
          </Link>
        );
      })}
    </nav>
  );
}
