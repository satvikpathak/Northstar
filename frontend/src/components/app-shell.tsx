"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { FlaskConical, GraduationCap, LayoutGrid, LogOut, Menu, Settings2 } from "lucide-react";
import { Logo } from "@/components/logo";
import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { HEALTH_COLORS } from "@/components/health";
import { useAuth } from "@/lib/auth";
import { MOCK } from "@/lib/config";
import { useProjects } from "@/lib/queries";
import type { Health } from "@/lib/types";
import { cn, initials } from "@/lib/utils";

function NavLink({ href, icon: Icon, children, active, onNavigate }: { href: string; icon: React.ComponentType<{ className?: string }>; children: React.ReactNode; active: boolean; onNavigate?: () => void }) {
  return (
    <Link
      href={href}
      onClick={onNavigate}
      aria-current={active ? "page" : undefined}
      className={cn(
        "flex h-8 items-center gap-2.5 rounded-md px-2.5 text-[13px] font-medium text-muted-foreground transition-colors outline-none hover:bg-accent hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring",
        active && "bg-accent text-foreground",
      )}
    >
      <Icon className="size-4 shrink-0" />
      <span className="truncate">{children}</span>
    </Link>
  );
}

function SidebarNav({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  const { user, isStaff } = useAuth();
  const projects = useProjects();
  const mine = (projects.data ?? []).slice(0, 8);

  return (
    <nav className="flex flex-1 flex-col gap-6 overflow-y-auto px-3 py-4 scrollbar-thin" aria-label="Main">
      <div className="grid gap-0.5">
        <NavLink href="/dashboard" icon={LayoutGrid} active={pathname === "/dashboard"} onNavigate={onNavigate}>
          Projects
        </NavLink>
        {isStaff && (
          <NavLink href="/faculty" icon={GraduationCap} active={pathname.startsWith("/faculty")} onNavigate={onNavigate}>
            Faculty overview
          </NavLink>
        )}
        {isStaff && (
          <NavLink href="/admin/agents" icon={Settings2} active={pathname.startsWith("/admin")} onNavigate={onNavigate}>
            Admin
          </NavLink>
        )}
      </div>
      <div>
        <p className="mb-1.5 px-2.5 text-[11px] font-medium tracking-[0.02em] text-muted-foreground">
          {user?.role === "student" ? "My projects" : "Projects"}
        </p>
        <div className="grid gap-0.5">
          {projects.isLoading &&
            Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="mx-2.5 my-1.5 h-4" />)}
          {mine.map((p) => {
            const href = `/projects/${p.id}`;
            const active = pathname === href || pathname.startsWith(`${href}/`);
            return (
              <Link
                key={p.id}
                href={href}
                onClick={onNavigate}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex h-8 items-center gap-2.5 rounded-md px-2.5 text-[13px] text-muted-foreground transition-colors outline-none hover:bg-accent hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring",
                  active && "bg-accent font-medium text-foreground",
                )}
              >
                <span className="size-2 shrink-0 rounded-full" style={{ background: HEALTH_COLORS[p.health as Health] ?? HEALTH_COLORS.unknown }} aria-hidden />
                <span className="truncate">{p.title.split(":")[0]}</span>
                {p.open_nudges > 0 && (
                  <span className="ml-auto rounded-full bg-foreground px-1.5 text-[10px] font-semibold text-background tabular-nums">{p.open_nudges}</span>
                )}
              </Link>
            );
          })}
          {projects.data && projects.data.length === 0 && <p className="px-2.5 text-xs text-muted-foreground">No projects yet</p>}
        </div>
      </div>
    </nav>
  );
}

function UserMenu() {
  const { user, logout } = useAuth();
  if (!user) return null;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button className="flex w-full items-center gap-2.5 rounded-md p-1.5 text-left outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring" aria-label="Account menu">
          <span className="grid size-7 shrink-0 place-items-center rounded-full bg-foreground text-[11px] font-semibold text-background">{initials(user.name)}</span>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-[13px] font-medium">{user.name}</span>
            <span className="block truncate text-[11px] text-muted-foreground capitalize">{user.role}</span>
          </span>
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" side="top" className="w-56">
        <DropdownMenuLabel className="truncate">{user.email}</DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={logout}>
          <LogOut /> Log out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function MockBanner() {
  if (!MOCK) return null;
  return (
    <div className="mx-3 mb-2 flex items-center gap-2 rounded-md border border-amber-500/30 bg-amber-500/10 px-2.5 py-1.5 text-[11px] text-amber-700 dark:text-amber-400">
      <FlaskConical className="size-3.5" /> Mock data mode
    </div>
  );
}

const CRUMB_LABELS: Record<string, string> = {
  dashboard: "Dashboard",
  projects: "Projects",
  faculty: "Faculty",
  admin: "Admin",
  runs: "Agent runs",
  evals: "Evaluation",
};

/** Where you are, from the URL: "Projects / 12 / Plan". Numeric segments stay as ids; the page itself shows titles. */
function Breadcrumb() {
  const path = usePathname() ?? "";
  const parts = path.split("/").filter(Boolean);
  return (
    <nav aria-label="Breadcrumb" className="hidden min-w-0 flex-1 items-center gap-1.5 text-xs text-muted-foreground lg:flex">
      {parts.map((seg, i) => {
        const href = "/" + parts.slice(0, i + 1).join("/");
        const label = CRUMB_LABELS[seg] ?? (/^\d+$/.test(seg) ? `#${seg}` : seg.charAt(0).toUpperCase() + seg.slice(1).replace(/-/g, " "));
        const last = i === parts.length - 1;
        return (
          <React.Fragment key={href}>
            {i > 0 && <span aria-hidden>/</span>}
            {last ? (
              <span aria-current="page" className="truncate font-medium text-foreground">
                {label}
              </span>
            ) : (
              <Link href={href} className="truncate transition-colors hover:text-foreground">
                {label}
              </Link>
            )}
          </React.Fragment>
        );
      })}
    </nav>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = React.useState(false);
  return (
    <div className="flex min-h-dvh">
      <aside className="sticky top-0 hidden h-dvh w-60 shrink-0 flex-col border-r bg-sidebar lg:flex">
        <div className="flex h-16 items-center justify-between px-4">
          <Logo href="/dashboard" className="text-[15px]" />
          <ThemeToggle />
        </div>
        <SidebarNav />
        <MockBanner />
        <div className="border-t p-2">
          <UserMenu />
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        {/* Frosted sticky header: the page scrolls under it. Breadcrumb on desktop, menu and logo on mobile. */}
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b border-foreground/10 bg-background/70 px-3 backdrop-blur-md backdrop-saturate-150 lg:h-12 lg:px-6">
          <Button variant="ghost" size="icon-sm" className="lg:hidden" onClick={() => setOpen(true)} aria-label="Open navigation">
            <Menu />
          </Button>
          <Logo href="/dashboard" className="text-[15px] lg:hidden" />
          <Breadcrumb />
          <span className="lg:hidden">
            <ThemeToggle />
          </span>
        </header>
        <Sheet open={open} onOpenChange={setOpen}>
          <SheetContent side="left" className="w-72 bg-sidebar sm:max-w-72">
            <SheetTitle className="sr-only">Navigation</SheetTitle>
            <div className="flex h-14 items-center px-4">
              <Logo href="/dashboard" className="text-[15px]" />
            </div>
            <SidebarNav onNavigate={() => setOpen(false)} />
            <MockBanner />
            <div className="border-t p-2">
              <UserMenu />
            </div>
          </SheetContent>
        </Sheet>
        <main id="main" className="min-w-0 flex-1">
          {children}
        </main>
      </div>
    </div>
  );
}
