"use client";

/**
 * The command menu (cmdk, MIT): jump to any page or project tab, switch the theme. Loaded lazily by
 * CommandProvider on first open. Navigation only; nothing here writes data.
 */

import * as React from "react";
import { useRouter } from "next/navigation";
import { Command } from "cmdk";
import { Dialog as DialogPrimitive } from "radix-ui";
import { useTheme } from "next-themes";
import {
  Activity,
  ArrowRight,
  Bot,
  CalendarRange,
  ClipboardCheck,
  CornerDownLeft,
  Database,
  FlaskConical,
  FolderKanban,
  GraduationCap,
  LayoutDashboard,
  Moon,
  Search,
  Settings2,
  Sun,
  Target,
  UserCog,
} from "lucide-react";
import { HEALTH_COLORS } from "@/components/health";
import { useProjects } from "@/lib/queries";
import { startRouteProgress } from "@/lib/route-progress";
import type { Health } from "@/lib/types";
import type { Shortcut } from "./command-provider";

const PAGE_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  "/dashboard": LayoutDashboard,
  "/faculty": GraduationCap,
  "/evals": FlaskConical,
  "/settings": UserCog,
  "/admin/agents": Settings2,
};

const TABS = [
  { seg: "", label: "Overview", icon: LayoutDashboard },
  { seg: "mentor", label: "Mentor", icon: Bot },
  { seg: "scope", label: "Scope", icon: Target },
  { seg: "datasets", label: "Datasets & Literature", icon: Database },
  { seg: "plan", label: "Plan", icon: CalendarRange },
  { seg: "reviews", label: "Reviews", icon: ClipboardCheck },
  { seg: "activity", label: "Activity", icon: Activity },
] as const;

function Keys({ keys }: { keys: string }) {
  return (
    <span className="ml-auto flex shrink-0 items-center gap-1" aria-hidden>
      {keys.split(" ").map((k, i) => (
        <kbd key={i} className="grid h-5 min-w-5 place-items-center rounded border bg-background px-1 font-mono text-[10px] text-muted-foreground">
          {k}
        </kbd>
      ))}
    </span>
  );
}

const ITEM =
  "group flex h-10 cursor-pointer items-center gap-3 rounded-md px-3 text-[13px] text-muted-foreground outline-none select-none data-[selected=true]:bg-accent data-[selected=true]:text-foreground [&_svg]:size-4 [&_svg]:shrink-0";
const GROUP =
  "[&_[cmdk-group-heading]]:px-3 [&_[cmdk-group-heading]]:pt-3 [&_[cmdk-group-heading]]:pb-1.5 [&_[cmdk-group-heading]]:text-[11px] [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:tracking-[0.02em] [&_[cmdk-group-heading]]:text-muted-foreground";

export default function CommandMenu({
  open,
  onOpenChange,
  initialSearch,
  shortcuts,
  returnFocus,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  initialSearch: string;
  shortcuts: Shortcut[];
  returnFocus: React.RefObject<HTMLElement | null>;
}) {
  const router = useRouter();
  const projects = useProjects();
  const { resolvedTheme, setTheme } = useTheme();
  const [search, setSearch] = React.useState(initialSearch);
  const [project, setProject] = React.useState<{ id: number; title: string } | null>(null);
  React.useEffect(() => {
    if (open) {
      setSearch(initialSearch);
      setProject(null);
    }
  }, [open, initialSearch]);

  const go = (href: string) => {
    onOpenChange(false);
    if (window.location.pathname === href) return; // already there: no navigation, no progress bar
    startRouteProgress();
    router.push(href);
  };

  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-black/40 backdrop-blur-[2px] data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=closed]:animate-out data-[state=closed]:fade-out-0" />
        <DialogPrimitive.Content
          aria-describedby={undefined}
          onCloseAutoFocus={(e) => {
            // Back to the control that opened the menu. If that was the search field in the phone menu, the menu has
            // closed and taken it away: the phone menu's own button is the next best place.
            const el = returnFocus.current;
            const target = el?.isConnected ? el : document.querySelector<HTMLElement>('button[aria-label="Open menu"]');
            if (target && target.getClientRects().length > 0) {
              e.preventDefault();
              target.focus({ preventScroll: true });
            }
          }}
          className="fixed top-[12dvh] left-1/2 z-50 w-[calc(100%-1.5rem)] max-w-xl -translate-x-1/2 overflow-hidden rounded-xl border bg-popover text-popover-foreground shadow-[0_32px_80px_-24px_rgb(0_0_0/0.45)] outline-none data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:zoom-in-[0.98] data-[state=closed]:animate-out data-[state=closed]:fade-out-0"
        >
          <DialogPrimitive.Title className="sr-only">Command menu</DialogPrimitive.Title>
          <Command
            loop
            label="Command menu"
            onKeyDown={(e) => {
              // Backspace on an empty search leaves a project's tab list.
              if (project && e.key === "Backspace" && !search) {
                e.preventDefault();
                setProject(null);
              }
            }}
          >
            <div className="flex items-center gap-3 border-b px-4">
              <Search className="size-4 shrink-0 text-muted-foreground" aria-hidden />
              {project && (
                <span className="max-w-[40%] shrink-0 truncate rounded-full bg-accent px-2 py-0.5 text-[11px] font-medium">{project.title.split(":")[0]}</span>
              )}
              <Command.Input
                value={search}
                onValueChange={setSearch}
                placeholder={project ? "Jump to a section…" : "Search pages and projects…"}
                className="h-12 min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-muted-foreground"
              />
              <kbd className="hidden h-5 items-center rounded border bg-background px-1.5 font-mono text-[10px] text-muted-foreground sm:flex">esc</kbd>
            </div>
            <Command.List className="max-h-[min(60dvh,420px)] scroll-py-2 overflow-y-auto p-2 scrollbar-thin">
              <Command.Empty className="px-3 py-8 text-center text-[13px] text-muted-foreground">Nothing matches “{search}”.</Command.Empty>
              {project ? (
                <Command.Group heading={project.title} className={GROUP}>
                  {TABS.map((t) => (
                    <Command.Item key={t.seg} value={t.label} onSelect={() => go(t.seg ? `/projects/${project.id}/${t.seg}` : `/projects/${project.id}`)} className={ITEM}>
                      <t.icon />
                      {t.label}
                    </Command.Item>
                  ))}
                </Command.Group>
              ) : (
                <>
                  <Command.Group heading="Go to" className={GROUP}>
                    {shortcuts.map((s) => {
                      const Icon = PAGE_ICONS[s.href] ?? ArrowRight;
                      return (
                        <Command.Item key={s.href} value={`page ${s.label}`} onSelect={() => go(s.href)} className={ITEM}>
                          <Icon />
                          <span className="truncate">{s.label}</span>
                          <Keys keys={s.keys} />
                        </Command.Item>
                      );
                    })}
                  </Command.Group>
                  {(projects.data?.length ?? 0) > 0 && (
                    <Command.Group heading="Projects" className={GROUP}>
                      {projects.data!.map((p) => (
                        <Command.Item
                          key={p.id}
                          value={`project ${p.id} ${p.title}`}
                          onSelect={() => {
                            setProject({ id: p.id, title: p.title });
                            setSearch("");
                          }}
                          className={ITEM}
                        >
                          <FolderKanban />
                          <span className="min-w-0 flex-1 truncate text-foreground">{p.title}</span>
                          <span className="size-2 shrink-0 rounded-full" style={{ background: HEALTH_COLORS[p.health as Health] ?? HEALTH_COLORS.unknown }} aria-hidden />
                          <ArrowRight className="opacity-0 group-data-[selected=true]:opacity-100" />
                        </Command.Item>
                      ))}
                    </Command.Group>
                  )}
                  <Command.Group heading="Preferences" className={GROUP}>
                    <Command.Item
                      value="theme switch dark light"
                      onSelect={() => {
                        setTheme(resolvedTheme === "dark" ? "light" : "dark");
                        onOpenChange(false);
                      }}
                      className={ITEM}
                    >
                      {resolvedTheme === "dark" ? <Sun /> : <Moon />}
                      Switch to the {resolvedTheme === "dark" ? "light" : "dark"} theme
                    </Command.Item>
                  </Command.Group>
                </>
              )}
            </Command.List>
            <div className="flex items-center gap-4 border-t px-4 py-2 text-[11px] text-muted-foreground">
              <span className="flex items-center gap-1.5">
                <CornerDownLeft className="size-3" aria-hidden /> open
              </span>
              <span className="flex items-center gap-1.5">
                <kbd className="font-mono">↑↓</kbd> move
              </span>
              {project && (
                <span className="flex items-center gap-1.5">
                  <kbd className="font-mono">⌫</kbd> back
                </span>
              )}
              <span className="ml-auto hidden sm:inline">
                <kbd className="font-mono">g</kbd> then a letter jumps from anywhere
              </span>
            </div>
          </Command>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
