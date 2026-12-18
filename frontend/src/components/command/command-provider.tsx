"use client";

/**
 * Command menu and keyboard shortcuts for every signed-in page.
 *
 * - ⌘K / Ctrl+K (or "/" outside a text field) opens the menu; the menu itself (cmdk) loads on first use, so pages
 *   that never open it never download it.
 * - "g" then a letter jumps to a page: d projects, f faculty, e ML evaluation, s settings, a admin. Only links the
 *   signed-in user already has in the sidebar are offered.
 * The menu only navigates (and switches the theme); it never changes data.
 */

import * as React from "react";
import { useRouter } from "next/navigation";
import { toast } from "sonner";
import { useAuth } from "@/lib/auth";
import { startRouteProgress } from "@/lib/route-progress";

type MenuProps = {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  initialSearch: string;
  shortcuts: Shortcut[];
  returnFocus: React.RefObject<HTMLElement | null>;
};

/** Stands in for the menu when its chunk cannot load (a tab left open across a deploy, a flaky network): says so once
 *  and closes, instead of letting the failed import reach the page's error boundary and replace the whole page. */
function MenuUnavailable({ open, onOpenChange }: MenuProps) {
  React.useEffect(() => {
    if (!open) return;
    toast.error("The command menu could not load", { description: "Reload the page to use it." });
    onOpenChange(false);
  }, [open, onOpenChange]);
  return null;
}

const CommandMenu = React.lazy(() =>
  import("./command-menu").catch(() => ({ default: MenuUnavailable as unknown as typeof import("./command-menu").default })),
);

export interface Shortcut {
  keys: string;
  label: string;
  href: string;
}

type Ctx = { open: (initial?: string, opener?: HTMLElement | null) => void; shortcuts: Shortcut[] };
const CommandContext = React.createContext<Ctx>({ open: () => {}, shortcuts: [] });

export function useCommandMenu() {
  return React.useContext(CommandContext);
}

/** The jump shortcuts this user may use (the same pages the sidebar links to). */
export function useShortcuts(): Shortcut[] {
  const { isStaff, user } = useAuth();
  return React.useMemo(() => {
    const list: Shortcut[] = [{ keys: "g d", label: "Projects", href: "/dashboard" }];
    if (isStaff) list.push({ keys: "g f", label: "Faculty overview", href: "/faculty" });
    list.push({ keys: "g e", label: "ML evaluation and trained models", href: "/evals" });
    list.push({ keys: "g s", label: "Settings", href: "/settings" });
    if (isStaff && !user?.demo) list.push({ keys: "g a", label: "Admin", href: "/admin/agents" });
    return list;
  }, [isStaff, user?.demo]);
}

function macLike(): boolean {
  return typeof navigator !== "undefined" && /Mac|iPhone|iPad|iPod/.test(navigator.platform);
}

function typingIn(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  const tag = target.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || !!target.closest("[role='combobox'],[role='listbox'],[role='menu'],[role='dialog']");
}

export function CommandProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const shortcuts = useShortcuts();
  const [state, setState] = React.useState<{ open: boolean; loaded: boolean; initial: string }>({ open: false, loaded: false, initial: "" });
  // Where focus goes back to when the menu closes: whatever had it when the menu opened (the dialog has no trigger
  // element of its own, since it opens from several buttons and from the keyboard).
  const returnFocus = React.useRef<HTMLElement | null>(null);
  // A button that opened it is passed in: Safari on macOS does not focus a button on click, so activeElement would
  // point at an earlier control.
  const remember = React.useCallback((opener?: HTMLElement | null) => {
    const active = document.activeElement;
    returnFocus.current = opener ?? (active instanceof HTMLElement && active !== document.body ? active : null);
  }, []);
  const open = React.useCallback(
    (initial = "", opener?: HTMLElement | null) => {
      remember(opener);
      setState({ open: true, loaded: true, initial });
    },
    [remember],
  );
  const setOpen = React.useCallback((o: boolean) => setState((s) => ({ ...s, open: o })), []);

  // "g" then a letter, within 1.2 s.
  const pendingG = React.useRef(0);
  React.useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented) return;
      const key = e.key.toLowerCase();
      // Cmd+K on Apple keyboards, Ctrl+K elsewhere. On a Mac, Ctrl+K stays the text fields' "delete to end of line".
      const mod = macLike() ? e.metaKey && !e.ctrlKey : e.ctrlKey && !e.metaKey;
      if (mod && !e.altKey && !e.shiftKey && key === "k") {
        e.preventDefault();
        setState((s) => {
          if (!s.open) remember();
          return { open: !s.open, loaded: true, initial: "" };
        });
        return;
      }
      if (e.metaKey || e.ctrlKey || e.altKey || typingIn(e.target)) return;
      if (key === "/") {
        e.preventDefault();
        open();
        return;
      }
      if (key === "g") {
        pendingG.current = performance.now();
        return;
      }
      if (pendingG.current && performance.now() - pendingG.current < 1200) {
        pendingG.current = 0;
        const hit = shortcuts.find((s) => s.keys === `g ${key}`);
        if (hit) {
          e.preventDefault();
          // Already there: nothing to load, so no progress bar left waiting for a URL change that never comes.
          if (window.location.pathname === hit.href) return;
          startRouteProgress();
          router.push(hit.href);
        }
      } else pendingG.current = 0;
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, remember, router, shortcuts]);

  const value = React.useMemo(() => ({ open, shortcuts }), [open, shortcuts]);
  return (
    <CommandContext.Provider value={value}>
      {children}
      {state.loaded && (
        <React.Suspense fallback={null}>
          <CommandMenu open={state.open} onOpenChange={setOpen} initialSearch={state.initial} shortcuts={shortcuts} returnFocus={returnFocus} />
        </React.Suspense>
      )}
    </CommandContext.Provider>
  );
}
