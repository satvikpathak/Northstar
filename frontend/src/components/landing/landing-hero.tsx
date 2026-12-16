"use client";

import * as React from "react";
import Link from "next/link";
import { Code, RotateCcw } from "lucide-react";
import { TryDemo } from "@/components/landing/try-demo";
import { ThemeToggle } from "@/components/theme-toggle";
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

function formatStat(s: HeroStat, p: number): string {
  return `${Math.round(s.value * p)}${s.suffix ?? ""}`;
}

export function LandingHero({ stats, nav, githubUrl }: { stats: HeroStat[]; nav: HeroNavItem[]; githubUrl: string }) {
  const { status, user } = useAuth();
  const authed = status === "authenticated" && !!user;

  const rootRef = React.useRef<HTMLDivElement>(null);
  const canvasRef = React.useRef<HTMLCanvasElement>(null);
  const wordRef = React.useRef<HTMLHeadingElement>(null);
  const logoRef = React.useRef<HTMLSpanElement>(null);
  const headerRef = React.useRef<HTMLElement>(null);
  const counterRef = React.useRef<HTMLDivElement>(null);
  const statRefs = React.useRef<(HTMLElement | null)[]>([]);
  const statsRef = React.useRef(stats);
  const [run, setRun] = React.useState(0);
  const [dockOpen, setDockOpen] = React.useState(false);

  React.useEffect(() => {
    const root = rootRef.current;
    const canvas = canvasRef.current;
    const wordmark = wordRef.current;
    const logo = logoRef.current;
    const header = headerRef.current;
    if (!root || !canvas || !wordmark || !logo || !header) return;

    let engine: ParticleEngine | null = null;
    let cancelled = false;
    let docked = false;
    let scrollLocked = false;
    let fadeMarked = false;
    const html = document.documentElement;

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
      setVar("--curtain", "0");
      setVar("--ui", "1");
      setCounts(1);
      unlockScroll();
    };

    // --- scroll: dock the wordmark into the top-left logo, and the section counter --------------------------------
    let ticking = false;
    const onScroll = () => {
      if (ticking) return;
      ticking = true;
      requestAnimationFrame(() => {
        ticking = false;
        const y = window.scrollY;
        const max = Math.max(1, html.scrollHeight - window.innerHeight);
        if (counterRef.current) counterRef.current.textContent = String(Math.round((y / max) * 100));
        const next = docked ? y > PARTICLE_CONFIG.dock.leaveAt : y > PARTICLE_CONFIG.dock.enterAt;
        if (next === docked) return;
        docked = next;
        if (docked) {
          // Slide the header from the about column to the right edge.
          const edge = parseFloat(getComputedStyle(root).getPropertyValue("--edge")) || 22;
          const right = header.offsetLeft + header.offsetWidth;
          setVar("--header-dx", `${Math.max(0, window.innerWidth - edge - right)}px`);
        }
        root.dataset.docked = String(docked);
        if (engine) engine.setDocked(docked);
        else root.dataset.logo = docked ? "on" : "off";
      });
    };
    window.addEventListener("scroll", onScroll, { passive: true });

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

    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduced || !supportsWebGL2()) {
      root.dataset.mode = "static";
      showFinal();
    } else {
      (async () => {
        // Load only the display face: the generated "Fallback" faces point at local() fonts that may not exist
        // (e.g. Arial on Linux), and one failed face would reject the whole load.
        const family = getComputedStyle(wordmark).fontFamily.split(",")[0].trim();
        await Promise.race([document.fonts.load(`900 100px ${family}`).catch(() => undefined), new Promise((r) => setTimeout(r, 2000))]);
        const { createParticleEngine } = await import("@/features/particles/engine");
        if (cancelled) return;
        // The CSS fallback intro starts at 1.6 s; if we are later than that (slow device), start settled.
        const intro = run > 0 || performance.now() < 1400;
        root.dataset.mode = "engine";
        if (intro) {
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
        });
        engine.setColor(intro ? INTRO_INK : ink);
        if (docked) engine.setDocked(true);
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
      themeObserver.disconnect();
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("wheel", skip);
      window.removeEventListener("touchstart", skip);
      window.removeEventListener("keydown", skipKey);
      window.removeEventListener("pointerdown", skip);
    };
  }, [run]);

  const replay = () => {
    const root = rootRef.current;
    if (root) {
      root.dataset.docked = "false";
      root.dataset.logo = "off";
    }
    window.scrollTo(0, 0);
    setRun((r) => r + 1);
  };

  return (
    <div ref={rootRef} className={styles.root} data-mode="boot" data-docked="false" data-logo="off">
      <div className={styles.curtain} aria-hidden />

      <div className={styles.hero}>
        <div className={styles.wordWrap}>
          <h1 ref={wordRef} className={styles.word} aria-label="Tessa">
            <span>tessa</span>
            <span>mentor</span>
          </h1>
        </div>

        <div className={`${styles.about} ${styles.ui}`}>
          <div className={styles.fadeOnDock}>
            <p>
              Tessa is an autonomous multi-agent mentor for final-year projects. It sharpens your scope, finds real data, plans against
              your deadline and reviews progress, then keeps checking in on its own.
            </p>
            <p>
              <TryDemo className={styles.link}>Try the demo →</TryDemo>
            </p>
          </div>
        </div>

        <div className={styles.ui}>
          <dl className={`${styles.stats} ${styles.fadeOnDock}`} aria-label="Tessa in numbers (counted from the codebase)">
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

      <Link href="/" className={styles.logo} aria-label="Tessa, back to top" onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}>
        <span ref={logoRef} className={styles.logoText} aria-hidden>
          <span>tessa</span>
          <span>mentor</span>
        </span>
      </Link>

      <header ref={headerRef} className={`${styles.header} ${styles.ui}`}>
        <a href="#about" className={styles.link}>
          About
        </a>
        <Link href={authed ? homeFor(user.role) : "/register"} className={styles.pill}>
          {authed ? "Open dashboard" : "Start a project"}
        </Link>
      </header>

      <nav className={`${styles.nav} ${styles.ui}`} aria-label="Sections">
        <ul>
          {nav.map((n) => (
            <li key={n.label}>
              {n.href.startsWith("http") ? (
                <a href={n.href} className={styles.link} target="_blank" rel="noreferrer">
                  {n.label}
                </a>
              ) : n.href.startsWith("#") ? (
                <a href={n.href} className={styles.link}>
                  {n.label}
                </a>
              ) : (
                <Link href={n.href} className={styles.link}>
                  {n.label}
                </Link>
              )}
            </li>
          ))}
        </ul>
      </nav>

      <div ref={counterRef} className={`${styles.counter} ${styles.ui}`} aria-hidden>
        0
      </div>

      <div className={styles.dock} data-open={dockOpen} onClick={() => setDockOpen(true)} onMouseLeave={() => setDockOpen(false)}>
        <ThemeToggle className={styles.dockSwitch} />
        <button type="button" className={styles.dockButton} onClick={replay} aria-label="Replay intro" title="Replay intro">
          <RotateCcw aria-hidden />
        </button>
        <a href={githubUrl} className={styles.dockButton} target="_blank" rel="noreferrer" aria-label="Source on GitHub" title="Source on GitHub">
          <Code aria-hidden />
        </a>
      </div>

      <div className={styles.spacer} aria-hidden />
    </div>
  );
}
