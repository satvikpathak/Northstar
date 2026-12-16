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
    <Link prefetch={false}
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
        <NavLink href="/evals" icon={FlaskConical} active={pathname.startsWith("/evals")} onNavigate={onNavigate}>
          ML evaluation and trained models
        </NavLink>
        {isStaff && (
          <NavLink href="/admin/agents" icon={Settings2} active={pathname.startsWith("/admin")} onNavigate={onNavigate}>
            Admin
          </NavLink>
        )}
      </div>
      <div>
        <p className="mb-1.5 px-2.5 text-[11px] font-medium tracking-wide text-muted-foreground/80 uppercase">
          {user?.role === "student" ? "My projects" : "Projects"}
        </p>
        <div className="grid gap-0.5">
          {projects.isLoading &&
            Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="mx-2.5 my-1.5 h-4" />)}
          {mine.map((p) => {
            const href = `/projects/${p.id}`;
            const active = pathname === href || pathname.startsWith(`${href}/`);
            return (
              <Link prefetch={false}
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
                  <span className="ml-auto rounded-full bg-primary/12 px-1.5 text-[10px] font-semibold text-primary tabular-nums">{p.open_nudges}</span>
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
          <span className="grid size-7 shrink-0 place-items-center rounded-full bg-gradient-to-br from-primary/80 to-violet-500 text-[11px] font-semibold text-white">{initials(user.name)}</span>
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

export function AppShell({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = React.useState(false);
  return (
    <div className="flex min-h-dvh">
      <aside className="sticky top-0 hidden h-dvh w-60 shrink-0 flex-col border-r bg-sidebar lg:flex">
        <div className="flex h-14 items-center justify-between px-4">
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
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b bg-background/85 px-3 backdrop-blur lg:hidden">
          <Button variant="ghost" size="icon-sm" onClick={() => setOpen(true)} aria-label="Open navigation">
            <Menu />
          </Button>
          <Logo href="/dashboard" className="text-[15px]" />
          <ThemeToggle />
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
