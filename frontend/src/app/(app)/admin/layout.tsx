"use client";

/** Admin section layout: faculty and admin only (RoleGate), with the Admin heading and the tabs between pages. */

import Link from "next/link";
import { usePathname } from "next/navigation";
import { BarChart3, Bot, ListChecks } from "lucide-react";
import { RoleGate } from "@/components/require-auth";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";

const TABS = [
  { href: "/admin/agents", label: "Agents", icon: Bot, adminOnly: false },
  { href: "/admin/checklists", label: "Checklists", icon: ListChecks, adminOnly: false },
  { href: "/admin/usage", label: "Usage", icon: BarChart3, adminOnly: true },
];

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { user } = useAuth();
  const tabs = TABS.filter((t) => !t.adminOnly || user?.role === "admin");
  return (
    <div className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 lg:py-8">
      <RoleGate roles={["faculty", "admin"]}>
        <div className="mb-6">
          <h1 className="font-display-tight text-[clamp(2.1rem,4.4vw,3.4rem)] [line-height:0.9]">Admin</h1>
          <p className="mt-3 text-sm text-muted-foreground">Change how the agents behave and how projects are reviewed. Changes apply to the next run.</p>
        </div>
        <nav aria-label="Admin sections" className="mb-6 flex gap-1 overflow-x-auto border-b scrollbar-thin">
          {tabs.map((t) => {
            const active = pathname.startsWith(t.href);
            const Icon = t.icon;
            return (
              <Link prefetch={false}
                key={t.href}
                href={t.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "-mb-px flex h-10 shrink-0 items-center gap-1.5 border-b-2 border-transparent px-2.5 text-[13px] font-medium text-muted-foreground transition-colors outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset",
                  active && "border-primary text-foreground",
                )}
              >
                <Icon className="size-3.5" /> {t.label}
              </Link>
            );
          })}
        </nav>
        {children}
      </RoleGate>
    </div>
  );
}
