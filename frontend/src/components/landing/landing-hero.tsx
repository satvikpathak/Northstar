"use client";

import * as React from "react";
import Link from "next/link";
import { TryDemo } from "@/components/landing/try-demo";
import { SiteNav } from "@/components/site-nav";
import { homeFor, useAuth } from "@/lib/auth";
import type { ParticleEngine } from "@/features/particles/engine";
import { PARTICLE_CONFIG } from "@/features/particles/config";
import { INTRO_END, bgProgress, countProgress, uiProgress } from "@/features/particles/timeline";
import styles from "./landing.module.css";

export interface HeroStat {
  label: string;
  value: number;
  suffix?: string;
}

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

function reducedMotion(): boolean {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function formatStat(s: HeroStat, p: number): string {
  return `${Math.round(s.value * p)}${s.suffix ?? ""}`;
}

export function LandingHero({ stats, nav }: { stats: HeroStat[]; nav: HeroNavItem[] }) {
  const { status, user } = useAuth();
  const authed = status === "authenticated" && !!user;

  const rootRef = React.useRef<HTMLDivElement>(null);
  const canvasRef = React.useRef<HTMLCanvasElement>(null);
  const wordRef = React.useRef<HTMLHeadingElement>(null);
  const logoRef = React.useRef<HTMLSpanElement>(null);
  const [active, setActive] = React.useState<string | undefined>(undefined);
  // The bar is invisible (opacity var(--ui) = 0) while the intro plays: keep it out of the tab order until then.
  const [navInert, setNavInert] = React.useState(false);
  const sectionIdsRef = React.useRef(nav.filter((n) => n.match).map((n) => n.match as string));
  const statRefs = React.useRef<(HTMLElement | null)[]>([]);
  const statsRef = React.useRef(stats);


  React.useEffect(() => {
    const root = rootRef.current;
    const canvas = canvasRef.current;
    const wordmark = wordRef.current;
    const logo = logoRef.current;
    if (!root || !canvas || !wordmark || !logo) return;

    let engine: ParticleEngine | null = null;
    let cancelled = false;
    let docked = false;
    let scrollLocked = false;
    let fadeMarked = false;
    const html = document.documentElement;
    // The spacer under the hero collapses when the wordmark docks, so the first section rises into view behind the
    // ribbons. Scroll anchoring would cancel that rise by scrolling along with it.
    const prevAnchor = html.style.overflowAnchor;
    html.style.overflowAnchor = "none";

    const setVar = (k: string, v: string) => root.style.setProperty(k, v);
    const stats = statsRef.current;
    const setCounts = (p: number) =>
      stats.forEach((s, i) => {
        const el = statRefs.current[i];
        if (el) el.textContent = formatStat(s, p);
      });
    const finalInk = () => parseRgb(getComputedStyle(root).color);
    const lockScroll = () => {
      scrollLocked = true;
      html.style.overflow = "hidden";
    };
    const unlockScroll = () => {
      if (!scrollLocked) return;
      scrollLocked = false;
      html.style.overflow = "";
    };
    const showFinal = () => {
      setNavInert(false);
      setVar("--curtain", "0");
      setVar("--ui", "1");
      setCounts(1);
      unlockScroll();
    };

    // --- scroll: dock the wordmark into the top-left logo -----------------------------------------------------------
    // Flying dock grains must never cross page content: hide them below the top of the first section.
    const firstSection = () => document.querySelector("main");
    const updateClip = () => {
      const top = firstSection()?.getBoundingClientRect().top ?? Infinity;
      engine?.setClip(top >= window.innerHeight ? Infinity : top);
    };
    let clipRaf = 0;
    let clipUntil = 0;
    const followClip = () => {
      // The section rises by a CSS transition, without scroll events: follow it every frame while it moves.
      clipUntil = performance.now() + 1600;
      if (clipRaf) return;
      const tick = () => {
        updateClip();
        clipRaf = performance.now() < clipUntil ? requestAnimationFrame(tick) : 0;
      };
      clipRaf = requestAnimationFrame(tick);
    };
    const applyDock = (next: boolean) => {
      if (next === docked) return;
      docked = next;
      root.dataset.docked = String(docked);
      if (engine) engine.setDocked(docked);
      else root.dataset.logo = docked ? "on" : "off";
      followClip();
    };
    let ticking = false;
    const onScroll = () => {
      if (ticking) return;
      ticking = true;
      requestAnimationFrame(() => {
        ticking = false;
        const y = window.scrollY;
        applyDock(docked ? y > PARTICLE_CONFIG.dock.leaveAt : y > PARTICLE_CONFIG.dock.enterAt);
        updateClip();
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
    window.addEventListener("resize", updateClip);

    // In-page links (#how, #faculty...) and deep links: dock first, without the rise animation, so the browser
    // scrolls to where the section really is once the spacer has collapsed.
    const jumpTo = (hash: string, smooth: boolean) => {
      const target = hash.length > 1 ? document.getElementById(decodeURIComponent(hash.slice(1))) : null;
      if (!target) return false;
      if (engine && !engine.introDone) engine.skipIntro();
      unlockScroll();
      root.dataset.instant = "true";
      applyDock(true);
      void root.offsetHeight;
      requestAnimationFrame(() => {
        delete root.dataset.instant;
        target.scrollIntoView({ behavior: smooth && !reducedMotion() ? "smooth" : "auto", block: "start" });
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
      if (engine?.introDone) engine.setColor(finalInk());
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
    if (reduced || !supportsWebGL2()) {
      root.dataset.mode = "static";
      showFinal();
      if (window.location.hash) jumpTo(window.location.hash, false);
    } else {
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
          if (window.location.hash) jumpTo(window.location.hash, false);
          return;
        }
        const { createParticleEngine } = await import("@/features/particles/engine");
        if (cancelled) return;
        // The CSS fallback intro starts at 1.6 s; if we are later than that (slow device), or the URL points at a
        // section, start settled.
        const intro = performance.now() < 1400 && !window.location.hash;
        root.dataset.mode = "engine";
        if (intro) {
          setNavInert(true);
          setVar("--curtain", "1");
          setVar("--ui", "0");
          setCounts(0);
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
            setVar("--ui", String(uiProgress(t)));
            setCounts(countProgress(t));
            engine?.setColor(mix(INTRO_INK, finalInk(), bg));
            if (t >= INTRO_END) showFinal();
          },
          onDocked: (d) => {
            root.dataset.logo = d ? "on" : "off";
          },
          onLost: () => {
            // The GPU context is gone: show the real text wordmark instead of a transparent one.
            engine = null;
            root.dataset.mode = "static";
            root.dataset.logo = "off";
            showFinal();
          },
        });
        engine.setColor(intro ? INTRO_INK : ink);
        updateClip();
        if (docked) engine.setDocked(true);
        else if (window.location.hash) jumpTo(window.location.hash, false);
      })().catch((err: unknown) => {
        console.warn("Particle engine unavailable, showing the static wordmark.", err);
        if (cancelled) return;
        root.dataset.mode = "static";
        showFinal();
      });
    }

    return () => {
      cancelled = true;
      engine?.destroy();
      engine = null;
      unlockScroll();
      html.style.overflowAnchor = prevAnchor;
      themeObserver.disconnect();
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", updateClip);
      if (clipRaf) cancelAnimationFrame(clipRaf);
      document.removeEventListener("click", onClick, true);
      window.removeEventListener("wheel", skip);
      window.removeEventListener("touchstart", skip);
      window.removeEventListener("keydown", skipKey);
      window.removeEventListener("pointerdown", skip);
    };
  }, []);

  return (
    <div ref={rootRef} className={styles.root} data-mode="boot" data-docked="false" data-logo="off">
      <div className={styles.curtain} aria-hidden />

      <div className={styles.hero}>
        <div className={styles.wordWrap}>
          {/* The clarity line hangs under the wordmark without moving it: the h1 stays centred like the reference. */}
          <div className={styles.wordBlock}>
            <h1 ref={wordRef} className={styles.word} aria-label="Northstar">
              <span>north</span>
              <span>star</span>
            </h1>
            <div className={`${styles.clarity} ${styles.ui}`}>
              <div className={styles.fadeOnDock}>
                <p>Autonomous academic project mentor.</p>
                <p className={styles.support}>Refines your scope, finds datasets, plans milestones and reviews your progress against a checklist.</p>
                {/* Phones: the one call to action sits under the line; on wider screens it lives in the top bar. */}
                <Link href={authed ? homeFor(user.role) : "/register"} className={`${styles.pill} ${styles.mobileCta}`}>
                  {authed ? "Open dashboard" : "Start a project"}
                </Link>
              </div>
            </div>
          </div>
        </div>

        <div className={`${styles.about} ${styles.ui}`}>
          <div className={styles.fadeOnDock}>
            <p>
              Northstar is an autonomous academic project mentor: a team of agents that refines your scope, finds datasets, plans
              milestones and reviews your progress against a checklist, then keeps checking in on its own.
            </p>
            <p>
              <TryDemo className={styles.link}>Try the demo →</TryDemo>
            </p>
          </div>
        </div>

        <div className={styles.ui}>
          <dl className={`${styles.stats} ${styles.fadeOnDock}`} aria-label="Northstar in numbers (counted from the codebase)">
            {stats.map((s, i) => (
              <React.Fragment key={s.label}>
                <dt>{s.label}</dt>
                <dd
                  ref={(el) => {
                    statRefs.current[i] = el;
                  }}
                >
                  {formatStat(s, 1)}
                </dd>
              </React.Fragment>
            ))}
          </dl>
        </div>
      </div>

      <canvas ref={canvasRef} className={styles.canvas} aria-hidden />

      <SiteNav
        transparentAtTop
        style={{ opacity: "var(--ui)" }}
        inert={navInert}
        menuExtra={<TryDemo className="inline-flex min-h-11 items-center text-base font-medium">Try the demo →</TryDemo>}
        logo={
          <Link href="/" className={styles.logo} aria-label="Northstar, back to top" onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}>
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
