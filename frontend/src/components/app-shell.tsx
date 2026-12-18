"use client";

/** Frame of every signed-in page: the shared SiteNav top bar with role-based links and the account menu (Settings,
 *  log out). */

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { FlaskConical, GraduationCap, LayoutGrid, LogOut, Settings2, UserCog } from "lucide-react";
import { SiteNav, type SiteNavLink } from "@/components/site-nav";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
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
        {isStaff && !user?.demo && (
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

/** Account menu entry for the Settings page (download my data, delete a project or the account). */
function SettingsItem() {
  return (
    <DropdownMenuItem asChild>
      <Link prefetch={false} href="/settings">
        <UserCog /> Settings
      </Link>
    </DropdownMenuItem>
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
        <SettingsItem />
        <DropdownMenuItem onSelect={() => logout()}>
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

/** Compact account button for the top bar: avatar, then name, email, Settings and log out. */
function AccountButton() {
  const { user, logout } = useAuth();
  if (!user) return null;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button className="grid size-9 place-items-center rounded-full bg-foreground text-[11px] font-semibold text-background outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background max-md:size-11" aria-label={`Account: ${user.name}`}>
          {initials(user.name)}
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-60">
        <DropdownMenuLabel className="grid">
          <span className="truncate">{user.name}</span>
          <span className="truncate text-xs font-normal text-muted-foreground">{user.email}</span>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <SettingsItem />
        <DropdownMenuItem onSelect={() => logout()}>
          <LogOut /> Log out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname() ?? "";
  const { isStaff, user } = useAuth();
  // The same top bar as the landing page, logged-in variant.
  const links: SiteNavLink[] = [
    { href: "/dashboard", label: "Projects", match: "/dashboard" },
    ...(isStaff
      ? [
          { href: "/faculty", label: "Faculty", match: "/faculty" },
          ...(user?.demo ? [] : [{ href: "/admin/agents", label: "Admin", match: "/admin" }]),
        ]
      : []),
  ];
  const active = links.find((l) => l.match && pathname.startsWith(l.match))?.match;
  return (
    <div className="min-h-dvh">
      <SiteNav
        links={links}
        active={active}
        right={<AccountButton />}
        menuExtra={
          <div className="lg:hidden">
            <SidebarNav />
            <MockBanner />
          </div>
        }
      />
      <div className="flex pt-14 md:pt-16">
        <aside className="sticky top-16 hidden h-[calc(100dvh-4rem)] w-60 shrink-0 flex-col border-r bg-sidebar lg:flex">
          <SidebarNav />
          <MockBanner />
          <div className="border-t p-2">
            <UserMenu />
          </div>
        </aside>
        <main id="main" className="min-w-0 flex-1">
          {children}
        </main>
      </div>
    </div>
  );
}
