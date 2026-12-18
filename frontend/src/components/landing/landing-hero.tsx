"use client";

/** Landing hero: the particle wordmark intro (features/particles), the top bar and the hero buttons. */

import * as React from "react";
import Link from "next/link";
import { TryDemo } from "@/components/landing/try-demo";
import { useDemoStatus } from "@/lib/demo";
import { usePublicAgents } from "@/lib/public";
import { SiteNav } from "@/components/site-nav";
import { homeFor, useAuth } from "@/lib/auth";
import type { ParticleEngine } from "@/features/particles/engine";
import type Lenis from "lenis";
import { INTRO_END, bgProgress, uiProgress } from "@/features/particles/timeline";
import { INTRO_HOLD_MAX_MS, canHoldForIntro, introStillWanted } from "@/features/particles/intro-gate";
import styles from "./landing.module.css";

export interface HeroNavItem {
  label: string;
  href: string;
  /** Section id that marks this link active while it is being read. */
  match?: string;
  external?: boolean;
}

/** Ink of the wordmark while it pours in on black (sampled from the reference: ~#dcdcdc). */
const INTRO_INK: [number, number, number] = [0xdc / 255, 0xdc / 255, 0xdc / 255];

function parseRgb(css: string): [number, number, number] {
  const m = css.match(/[\d.]+/g);
  if (!m || m.length < 3) return [0, 0, 0];
  return [Number(m[0]) / 255, Number(m[1]) / 255, Number(m[2]) / 255];
}

function mix(a: [number, number, number], b: [number, number, number], t: number): [number, number, number] {
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
}

function supportsWebGL2(): boolean {
  try {
    return !!document.createElement("canvas").getContext("webgl2");
  } catch {
    return false;
  }
}

/** The dock is scrubbed over this many viewport heights of scroll (the hero stays pinned meanwhile); then the pin
 *  releases and section 01 comes up at normal scroll speed. Must match .spacer in landing.module.css. */
const HERO_PIN = 0.65;
// Section 01 follows the hero at once (.spacer = 100svh) and rises under the travelling word (the canvas
// draws above it), so the screen is never near-empty during or after the dock.

function reducedMotion(): boolean {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export function LandingHero({ nav }: { nav: HeroNavItem[] }) {
  const { status, user } = useAuth();
  const demo = useDemoStatus();
  const agentCount = usePublicAgents().data?.count;
  const authed = status === "authenticated" && !!user;

  const rootRef = React.useRef<HTMLDivElement>(null);
  const canvasRef = React.useRef<HTMLCanvasElement>(null);
  const wordRef = React.useRef<HTMLHeadingElement>(null);
  const logoRef = React.useRef<HTMLSpanElement>(null);
  const [active, setActive] = React.useState<string | undefined>(undefined);
  // The bar is invisible (opacity var(--ui) = 0) while the intro plays: keep it out of the tab order until then.
  const [navInert, setNavInert] = React.useState(false);
  const [navOnDark, setNavOnDark] = React.useState(false);
  // The docked logo is drawn by the particle engine; over an inverted band its ink flips with the bar.
  const inkRef = React.useRef<(() => void) | null>(null);
  const navOnDarkRef = React.useRef(false);
  React.useEffect(() => {
    navOnDarkRef.current = navOnDark;
    inkRef.current?.();
    // Read again once the bar's colour transition has finished.
    const id = window.setTimeout(() => inkRef.current?.(), 350);
    return () => window.clearTimeout(id);
  }, [navOnDark]);

  // Invert the bar while an inverted band passes under it (the strip behind the bar's middle line).
  React.useEffect(() => {
    const bands = [...document.querySelectorAll<HTMLElement>('[data-surface="invert"]')];
    if (!bands.length) return;
    const under = new Set<Element>();
    let io: IntersectionObserver | null = null;
    const watch = () => {
      io?.disconnect();
      under.clear();
      const half = (window.innerWidth >= 768 ? 64 : 56) / 2;
      io = new IntersectionObserver(
        (es) => {
          es.forEach((e) => (e.isIntersecting ? under.add(e.target) : under.delete(e.target)));
          setNavOnDark(under.size > 0);
        },
        { rootMargin: `-${half}px 0px -${Math.max(0, window.innerHeight - half - 1)}px 0px` },
      );
      bands.forEach((b) => io?.observe(b));
    };
    watch();
    window.addEventListener("resize", watch);
    return () => {
      io?.disconnect();
      window.removeEventListener("resize", watch);
    };
  }, []);
  const sectionIdsRef = React.useRef(nav.filter((n) => n.match).map((n) => n.match as string));

  React.useEffect(() => {
    const root = rootRef.current;
    const canvas = canvasRef.current;
    const wordmark = wordRef.current;
    const logo = logoRef.current;
    if (!root || !canvas || !wordmark || !logo) return;

    let engine: ParticleEngine | null = null;
    let lenis: Lenis | null = null;
    let cancelled = false;
    let docked = false;
    let scrollLocked = false;
    let fadeMarked = false;
    // The hero copy, its button and the bar take clicks as soon as they are visibly in (half faded in), not only when
    // the whole intro timeline ends about a second later: a visible button that ignores a click reads as broken.
    let uiLive = false;
    let holdTimer: number | undefined;
    const html = document.documentElement;
    // The spacer under the hero collapses when the wordmark docks, so the first section rises into view behind the
    // ribbons. Scroll anchoring would cancel that rise by scrolling along with it.
    const prevAnchor = html.style.overflowAnchor;
    html.style.overflowAnchor = "none";

    const setVar = (k: string, v: string) => root.style.setProperty(k, v);
    const finalInk = () => parseRgb(getComputedStyle(root).color);
    const lockScroll = () => {
      scrollLocked = true;
      html.style.overflow = "hidden";
      lenis?.stop();
    };
    const unlockScroll = () => {
      if (!scrollLocked) return;
      scrollLocked = false;
      html.style.overflow = "";
      lenis?.start();
    };
    // Ink of the docked logo: the bar's colour (inverted over a dark band), else the page foreground.
    const logoLink = logo.parentElement ?? logo;
    const inkNow = () => parseRgb(getComputedStyle(docked && navOnDarkRef.current ? logoLink : root).color);
    inkRef.current = () => {
      if (engine?.introDone) engine.setColor(inkNow());
    };
    const showFinal = () => {
      setNavInert(false);
      setVar("--curtain", "0");
      setVar("--ui", "1");
      unlockScroll();
    };

    // --- scroll: dock the wordmark into the top-left logo -----------------------------------------------------------
    const applyDock = (p: number) => {
      engine?.setDockProgress(p);
      const next = p >= 1;
      if (next === docked) return;
      docked = next;
      root.dataset.docked = String(docked);
      // With the engine the logo link turns on when the grains have landed (onDocked); off at once when leaving.
      if (!engine || !docked) root.dataset.logo = docked ? "on" : "off";
    };
    let ticking = false;
    const onScroll = () => {
      if (ticking) return;
      ticking = true;
      requestAnimationFrame(() => {
        ticking = false;
        const y = window.scrollY;
        // Dock progress = scroll position through the pin, so every wheel tick moves it a little and scrolling back
        // reverses it exactly.
        const pin = Math.min(1, Math.max(0, y / (window.innerHeight * HERO_PIN)));
        applyDock(pin);
        // The copy and the bottom row scroll away at normal speed (as if in the page flow) and fade on the way.
        setVar("--pin", pin.toFixed(4));
        root.dataset.heroOut = String(pin >= 0.4);
        // The nav underlines the section whose top has passed the middle of the screen.
        let current: string | undefined;
        if (docked)
          for (const id of sectionIdsRef.current) {
            const el = document.getElementById(id);
            if (el && el.getBoundingClientRect().top <= window.innerHeight * 0.5) current = id;
          }
        setActive(current);
      });
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    // The pin is measured in viewport heights: a resize (or a phone's URL bar) changes where the dock is.
    window.addEventListener("resize", onScroll);

    // In-page links (#how, #faculty...) and deep links: scroll there (the dock follows the scroll position).
    const jumpTo = (hash: string, smooth: boolean) => {
      const target = hash.length > 1 ? document.getElementById(decodeURIComponent(hash.slice(1))) : null;
      if (!target) return false;
      if (engine && !engine.introDone) engine.skipIntro();
      unlockScroll();
      requestAnimationFrame(() => {
        if (lenis) lenis.scrollTo(target, { immediate: !smooth });
        else target.scrollIntoView({ behavior: smooth && !reducedMotion() ? "smooth" : "auto", block: "start" });
      });
      return true;
    };
    const onClick = (e: MouseEvent) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const a = e.target instanceof Element ? e.target.closest("a[href^='#']") : null;
      const hash = a?.getAttribute("href");
      if (!hash || hash === "#") return;
      if (jumpTo(hash, true)) {
        e.preventDefault();
        history.replaceState(null, "", hash);
      }
    };
    // Capture phase: runs before next/link's own handler, which then sees defaultPrevented and stands aside.
    document.addEventListener("click", onClick, true);

    // --- theme: the particle ink follows the foreground colour ----------------------------------------------------
    const themeObserver = new MutationObserver(() => {
      if (engine?.introDone) engine.setColor(inkNow());
    });
    themeObserver.observe(html, { attributes: true, attributeFilter: ["class"] });

    // --- any input skips the intro ---------------------------------------------------------------------------------
    const skip = () => {
      if (engine && !engine.introDone) engine.skipIntro();
    };
    const skipKey = (e: KeyboardEvent) => {
      if (e.key !== "Tab") skip();
    };
    window.addEventListener("wheel", skip, { passive: true });
    window.addEventListener("touchstart", skip, { passive: true });
    window.addEventListener("keydown", skipKey);
    window.addEventListener("pointerdown", skip);

    const reduced = reducedMotion();
    // Smooth wheel scrolling (Lenis, duration ~1.1 s, ease-out expo); touch stays native. Not with reduced motion.
    if (!reduced)
      void import("lenis").then(({ default: L }) => {
        if (cancelled) return;
        lenis = new L({ duration: 1.1, easing: (x) => Math.min(1, 1.001 - Math.pow(2, -10 * x)), autoRaf: true });
        if (scrollLocked) lenis.stop();
      });
    if (reduced || !supportsWebGL2()) {
      root.dataset.mode = "static";
      showFinal();
      onScroll(); // sync the scroll-linked state (a reload can land mid-page)
      if (window.location.hash) jumpTo(window.location.hash, false);
    } else {
      // Hold the black curtain (stop the CSS fallback fade) while the font and the engine load, if it is still black.
      const curtain = root.querySelector<HTMLElement>("[data-curtain]");
      const heldAt = performance.now();
      const held = canHoldForIntro({
        curtainOpacity: curtain ? parseFloat(getComputedStyle(curtain).opacity) : 0,
        hash: window.location.hash,
        reducedMotion: false,
        webgl2: true,
      });
      if (held) {
        root.dataset.mode = "hold";
        setNavInert(true);
        setVar("--ui", "0");
        // The budget is enforced on its own clock: if the font or the engine never arrive, reveal the page anyway.
        holdTimer = window.setTimeout(() => {
          if (cancelled || root.dataset.mode !== "hold") return;
          root.dataset.mode = "static";
          showFinal();
          onScroll();
        }, INTRO_HOLD_MAX_MS);
      }
      (async () => {
        // Load only the display face: the generated "Fallback" faces point at local() fonts that may not exist
        // (e.g. Arial on Linux), and one failed face would reject the whole load.
        const cs = getComputedStyle(wordmark);
        const face = `${cs.fontWeight} 100px ${cs.fontFamily.split(",")[0].trim()}`;
        await Promise.race([
          document.fonts
            .load(face)
            .then(() => document.fonts.ready)
            .catch(() => undefined),
          new Promise((r) => setTimeout(r, 2000)),
        ]);
        // Never let the sampler trace a fallback face: if the wordmark face is not ready, give it one more chance.
        if (!document.fonts.check(face)) await Promise.race([document.fonts.ready, new Promise((r) => setTimeout(r, 1000))]);
        if (cancelled) return;
        if (!document.fonts.check(face)) {
          // Still no face (blocked font, very slow network): show the plain wordmark rather than particles of the wrong shape.
          root.dataset.mode = "static";
          showFinal();
          onScroll(); // sync the scroll-linked state (a reload can land mid-page)
          if (window.location.hash) jumpTo(window.location.hash, false);
          return;
        }
        const { createParticleEngine } = await import("@/features/particles/engine");
        if (cancelled) return;
        // Play the intro only if the curtain was held and the engine arrived within the hold budget; else start settled.
        const intro = held && introStillWanted(heldAt, performance.now());
        window.clearTimeout(holdTimer);
        root.dataset.mode = "engine";
        if (intro) {
          setNavInert(true);
          setVar("--curtain", "1");
          setVar("--ui", "0");
          lockScroll();
          window.scrollTo(0, 0);
        } else showFinal();
        const ink = finalInk();
        engine = createParticleEngine({
          canvas,
          wordmark,
          logo,
          intro,
          onFrame: (t) => {
            const bg = bgProgress(t);
            // Timeline probe for DevTools and the comparison harness: wall time at which the fade really starts.
            if (bg > 0 && !fadeMarked) {
              fadeMarked = true;
              performance.mark("tessa:bg-fade-start", { detail: { introTime: t } });
            }
            setVar("--curtain", String(1 - bg));
            const ui = uiProgress(t);
            setVar("--ui", String(ui));
            if (!uiLive && ui >= 0.5) {
              uiLive = true;
              setNavInert(false);
            }
            engine?.setColor(mix(INTRO_INK, finalInk(), bg));
            if (t >= INTRO_END) showFinal();
          },
          onDocked: (d) => {
            root.dataset.logo = d ? "on" : "off";
            if (d) inkRef.current?.();
          },
          onLost: () => {
            // The GPU context is gone: show the real text wordmark instead of a transparent one.
            engine = null;
            root.dataset.mode = "static";
            root.dataset.logo = docked ? "on" : "off";
            showFinal();
            onScroll(); // sync the scroll-linked state (a reload can land mid-page)
          },
        });
        engine.setColor(intro ? INTRO_INK : ink);
        onScroll();
        if (window.location.hash) jumpTo(window.location.hash, false);
      })().catch((err: unknown) => {
        console.warn("Particle engine unavailable, showing the static wordmark.", err);
        if (cancelled) return;
        root.dataset.mode = "static";
        showFinal();
        onScroll(); // sync the scroll-linked state (a reload can land mid-page)
      });
    }

    return () => {
      cancelled = true;
      window.clearTimeout(holdTimer);
      engine?.destroy();
      engine = null;
      inkRef.current = null;
      lenis?.destroy();
      lenis = null;
      unlockScroll();
      html.style.overflowAnchor = prevAnchor;
      themeObserver.disconnect();
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
      document.removeEventListener("click", onClick, true);
      window.removeEventListener("wheel", skip);
      window.removeEventListener("touchstart", skip);
      window.removeEventListener("keydown", skipKey);
      window.removeEventListener("pointerdown", skip);
    };
  }, []);

  return (
    <div ref={rootRef} className={styles.root} data-mode="boot" data-docked="false" data-logo="off">
      <div className={styles.curtain} data-curtain aria-hidden />

      <div className={styles.hero}>
        {/* A quiet dot grid under the page, and two registration marks at the edges (as in the reference's frame). */}
        <div className={`${styles.texture} ${styles.ui}`} aria-hidden />
        <span className={`${styles.mark} ${styles.markLeft} ${styles.ui}`} aria-hidden />
        <span className={`${styles.mark} ${styles.markRight} ${styles.ui}`} aria-hidden />
        <div className={styles.wordWrap}>
          {/* The clarity line hangs under the wordmark without moving it: the h1 stays centred like the reference. */}
          <div className={styles.wordBlock}>
            <h1 ref={wordRef} className={styles.word} aria-label="Northstar">
              <span>north</span>
              <span>star</span>
            </h1>
            <div className={`${styles.clarity} ${styles.ui}`} inert={navInert}>
              <div className={styles.copy} data-hero-copy>
                <p>Autonomous academic project mentor.</p>
                <p className={styles.support}>Refines your scope, finds datasets, plans milestones and reviews your progress against a checklist.</p>
                {/* The one call to action. Signed-in users go to their dashboard; with the public demo on, one click opens it
                    (no sign-up, no key); without it, sign-up. */}
                <div className={styles.cta}>
                  {authed ? (
                    <Link prefetch={false} href={homeFor(user.role)} className={styles.pill}>
                      Open dashboard
                    </Link>
                  ) : !demo.known ? (
                    // Same size as the real button, so nothing moves when the API answers.
                    <span className={styles.pill} style={{ visibility: "hidden" }} aria-hidden>
                      Try the demo, no sign-up
                    </span>
                  ) : demo.on ? (
                    <TryDemo className={styles.pill}>Try the demo, no sign-up</TryDemo>
                  ) : (
                    <Link prefetch={false} href="/register" className={styles.pill}>
                      Start a project
                    </Link>
                  )}
                </div>
              </div>
            </div>
          </div>
        </div>

        <div className={`${styles.bottomRow} ${styles.ui}`} inert={navInert}>
          <div className={styles.bottomInner}>
            <p className={styles.meta}>
              {agentCount ? `${agentCount} agents · ` : ""}human approval · source on GitHub
            </p>
            <a href="#about" className={styles.scrollCue}>
              Scroll
              <span className={styles.scrollLine} aria-hidden />
            </a>
            <p className={`${styles.meta} ${styles.metaRight}`}>Academic project mentor</p>
          </div>
        </div>
      </div>

      <canvas ref={canvasRef} className={styles.canvas} aria-hidden />

      <SiteNav
        transparentAtTop
        hideOnScroll={false}
        className={navOnDark ? styles.navInvert : undefined}
        style={{ opacity: "var(--ui)" }}
        inert={navInert}
        menuExtra={<TryDemo className="inline-flex min-h-11 items-center text-base font-medium">Try the demo, no sign-up →</TryDemo>}
        logo={
          <Link prefetch={false} href="/" className={styles.logo} aria-label="Northstar, back to top" onClick={() => window.scrollTo({ top: 0, behavior: reducedMotion() ? "auto" : "smooth" })}>
            {/* The particles dock into this element: the engine measures it. */}
            <span ref={logoRef} className={styles.logoText} aria-hidden>
              <span>north</span>
              <span>star</span>
            </span>
          </Link>
        }
        links={nav}
        active={active}
        signIn={!authed}
        cta={authed ? { href: homeFor(user.role), label: "Open dashboard" } : { href: "/register", label: "Start a project" }}
      />

      <div className={styles.spacer} aria-hidden />
    </div>
  );
}
