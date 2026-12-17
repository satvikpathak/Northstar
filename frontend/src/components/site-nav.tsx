"use client";

/** The shared top bar (SiteNav) for the landing page and the app, with its phone menu. */

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Dialog as DialogPrimitive } from "radix-ui";
import { Menu, X } from "lucide-react";
import { Logo } from "@/components/logo";
import { ThemeToggle } from "@/components/theme-toggle";
import { cn } from "@/lib/utils";

export interface SiteNavLink {
  href: string;
  label: string;
  /** Section id (landing) or route prefix (app) that marks this link active. */
  match?: string;
  external?: boolean;
}

export interface SiteNavProps {
  links: SiteNavLink[];
  /** The id or route prefix that is active now (underlined). */
  active?: string;
  /** Replaces the default logo. The landing passes the element its particles dock into. */
  logo?: React.ReactNode;
  /** Black pill on the right. */
  cta?: { href: string; label: string };
  /** Plain "Sign in" link before the pill (logged-out pages). */
  signIn?: boolean;
  /** Extra controls on the right (the app passes the account menu). */
  right?: React.ReactNode;
  /** Transparent until the page scrolls (landing). The app bar is always frosted. */
  transparentAtTop?: boolean;
  /** Extra style, e.g. the landing's intro fade (opacity: var(--ui)). */
  style?: React.CSSProperties;
  /** Not interactive and out of the tab order (the landing sets this while the bar is faded out for the intro). */
  inert?: boolean;
  /** Extra content at the bottom of the phone menu (project links, demo entry, notices). */
  menuExtra?: React.ReactNode;
  /** Slide away while scrolling down. The landing keeps the bar (and its docked wordmark) in place. */
  hideOnScroll?: boolean;
  className?: string;
}

/**
 * The one top bar for the landing and the app. Monochrome; transparent over the hero, then a frosted surface with a
 * hairline once the page scrolls; slides away while scrolling down and returns on the way up; the active link is
 * underlined (hideOnScroll=false keeps it in place). Under 768 px it collapses to the logo and a menu button that opens a full-screen menu.
 */
export function SiteNav({ links, active, logo, cta, signIn, right, transparentAtTop = false, style, inert, menuExtra, hideOnScroll = true, className }: SiteNavProps) {
  const [scrolled, setScrolled] = React.useState(false);
  const [hidden, setHidden] = React.useState(false);
  // The phone menu belongs to the page it was opened on, so any navigation closes it: also a link that is not one of
  // the menu's own (Settings in the account menu), which has no onClick here to close it.
  const pathname = usePathname();
  const [openOn, setOpenOn] = React.useState<string | null>(null);
  // Forget a menu left open on another page, or going back to that page would show it again.
  if (openOn !== null && openOn !== pathname) setOpenOn(null);
  const open = openOn !== null && openOn === pathname;
  const setOpen = React.useCallback((next: boolean) => setOpenOn(next ? pathname : null), [pathname]);

  React.useEffect(() => {
    let lastY = window.scrollY;
    let raf = 0;
    const onScroll = () => {
      if (raf) return;
      raf = requestAnimationFrame(() => {
        raf = 0;
        const y = window.scrollY;
        setScrolled(y > 8);
        const dy = y - lastY;
        if (Math.abs(dy) > 6) {
          setHidden(hideOnScroll && dy > 0 && y > 120);
          lastY = y;
        }
      });
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      window.removeEventListener("scroll", onScroll);
      cancelAnimationFrame(raf);
    };
  }, [hideOnScroll]);

  const solid = scrolled || !transparentAtTop;

  return (
    <header
      style={style}
      inert={inert}
      // A keyboard user tabbing into the bar while it is slid away brings it back, so focus is never off-screen.
      onFocusCapture={() => setHidden(false)}
      className={cn(
        "fixed inset-x-0 top-0 z-40 transition-[transform,background-color,border-color] duration-500 ease-[cubic-bezier(0.16,1,0.3,1)] motion-reduce:transition-none",
        solid ? "border-b border-foreground/10 bg-background/75 backdrop-blur-md backdrop-saturate-150" : "border-b border-transparent bg-transparent",
        hidden && !open && "-translate-y-full",
        className,
      )}
    >
      <div className="flex h-14 items-center gap-6 px-[max(16px,1.77vw)] md:h-16">
        <div className="flex min-w-0 flex-1 items-center">{logo ?? <Logo href="/" className="text-[15px]" />}</div>

        <nav aria-label="Primary" className="hidden items-center gap-7 md:flex">
          {links.map((l) => (
            <Link prefetch={false}
              key={l.href}
              href={l.href}
              aria-current={active && l.match === active ? "true" : undefined}
              {...(l.external ? { target: "_blank", rel: "noreferrer" } : {})}
              className="nav-underline text-sm font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-4 focus-visible:ring-offset-background"
            >
              {l.label}
            </Link>
          ))}
        </nav>

        <div className="hidden items-center gap-4 md:flex">
          <ThemeToggle />
          {signIn && (
            <Link prefetch={false} href="/login" className="nav-underline text-sm font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring">
              Sign in
            </Link>
          )}
          {right}
          {cta && (
            <Link prefetch={false}
              href={cta.href}
              className="inline-flex h-9 items-center rounded-full bg-foreground px-4 text-sm font-medium text-background transition-opacity duration-300 outline-none hover:opacity-85 focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background"
            >
              {cta.label}
            </Link>
          )}
        </div>

        <DialogPrimitive.Root open={open} onOpenChange={setOpen}>
          <DialogPrimitive.Trigger asChild>
            <button type="button" aria-label="Open menu" className="-mr-2 grid size-11 place-items-center rounded-full outline-none focus-visible:ring-2 focus-visible:ring-ring md:hidden">
              <Menu className="size-5" aria-hidden />
            </button>
          </DialogPrimitive.Trigger>
          <DialogPrimitive.Portal>
            <DialogPrimitive.Content className="fixed inset-0 z-50 flex flex-col bg-background text-foreground outline-none data-[state=open]:animate-in data-[state=open]:fade-in-0">
              <DialogPrimitive.Title className="sr-only">Menu</DialogPrimitive.Title>
              <DialogPrimitive.Description className="sr-only">Site navigation</DialogPrimitive.Description>
              <div className="flex h-14 items-center justify-between px-4">
                <Logo href="/" className="text-[15px]" />
                <DialogPrimitive.Close asChild>
                  <button type="button" aria-label="Close menu" className="-mr-2 grid size-11 place-items-center rounded-full outline-none focus-visible:ring-2 focus-visible:ring-ring">
                    <X className="size-5" aria-hidden />
                  </button>
                </DialogPrimitive.Close>
              </div>
              <nav aria-label="Primary" className="flex flex-1 flex-col justify-center gap-1 px-6">
                {links.map((l, i) => (
                  <Link prefetch={false}
                    key={l.href}
                    href={l.href}
                    onClick={() => setOpen(false)}
                    aria-current={active && l.match === active ? "true" : undefined}
                    {...(l.external ? { target: "_blank", rel: "noreferrer" } : {})}
                    className="motion-enter flex min-h-14 items-center text-[clamp(32px,9vw,48px)] leading-none font-normal tracking-[-0.03em] outline-none focus-visible:underline aria-[current]:underline"
                    style={{ "--i": i } as React.CSSProperties}
                  >
                    {l.label}
                  </Link>
                ))}
              </nav>
              {menuExtra && (
                <div className="motion-enter max-h-[40dvh] overflow-y-auto border-t border-foreground/10 px-6 py-4" style={{ "--i": links.length } as React.CSSProperties} onClick={() => setOpen(false)}>
                  {menuExtra}
                </div>
              )}
              <div className="motion-enter flex items-center justify-between gap-4 border-t border-foreground/10 px-6 py-5" style={{ "--i": links.length + 1 } as React.CSSProperties}>
                <ThemeToggle />
                <div className="flex items-center gap-4">
                  {signIn && (
                    <Link prefetch={false} href="/login" onClick={() => setOpen(false)} className="inline-flex min-h-11 items-center text-base font-medium">
                      Sign in
                    </Link>
                  )}
                  {right}
                  {cta && (
                    <Link prefetch={false} href={cta.href} onClick={() => setOpen(false)} className="inline-flex h-11 items-center rounded-full bg-foreground px-5 text-base font-medium text-background">
                      {cta.label}
                    </Link>
                  )}
                </div>
              </div>
            </DialogPrimitive.Content>
          </DialogPrimitive.Portal>
        </DialogPrimitive.Root>
      </div>
    </header>
  );
}
