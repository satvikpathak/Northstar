"use client";

/** Landing section: a draggable 3D ring of app screenshots; each one opens that page in the demo. */

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { motionAllowed } from "@/lib/motion/config";
import { useDemoMode } from "@/lib/demo";
import { TryDemo } from "../try-demo";
import { SectionFrame, type SectionProps } from "./section-frame";
import styles from "./sections.module.css";

/*
 * "See it work": real screenshots of the app (production build, demo data, both themes, greyscale, 2x) on a 3D ring
 * the visitor can drag. It follows the GSAP 3D carousel pattern: the ring is seen from inside, so the panel on the
 * far side faces the viewer; side panels fade by -cos(angle)^2.2; each screenshot slides inside its frame as the
 * ring turns, so the picture sits deeper than the frame. Dragging throws with inertia and snaps to a panel; a click
 * (or the button) opens that page in the demo. GSAP and its plugins are self-hosted from npm and loaded on demand.
 */
const PANELS = [
  { key: "dashboard", title: "Dashboard", note: "every project, its health and the next step", to: "/dashboard", role: "student" },
  { key: "scope", title: "Scope", note: "the Scope Refiner's proposal, as a diff to accept", to: "/projects/{project}/scope", role: "student" },
  { key: "datasets", title: "Datasets", note: "real datasets with a fit score and licence", to: "/projects/{project}/datasets", role: "student" },
  { key: "plan", title: "Plan", note: "milestones on a Gantt chart against the deadline", to: "/projects/{project}/plan", role: "student" },
  { key: "reviews", title: "Reviews", note: "a submission scored against the checklist", to: "/projects/{project}/reviews", role: "student" },
  { key: "mentor", title: "Mentor", note: "the chat, where every step an agent takes is shown", to: "/projects/{project}/mentor", role: "student" },
  { key: "faculty", title: "Faculty", note: "every team's progress on one page", to: "/faculty", role: "faculty" },
] as const;

const STEP = 360 / PANELS.length;
/** Degrees of ring turn per pixel dragged. */
const DEG_PER_PX = 0.22;

/** How much panel i faces the viewer (1 = straight on) at ring rotation `rot`. */
function facing(rot: number, i: number) {
  return -Math.cos(((rot - 180 - i * STEP) * Math.PI) / 180);
}

export function SeeItWork(props: SectionProps) {
  const demo = useDemoMode();
  const { status } = useAuth();
  const authed = status === "authenticated";
  const router = useRouter();
  const frontRef = React.useRef(0);
  const [announce, setAnnounce] = React.useState("");
  const stageRef = React.useRef<HTMLDivElement>(null);
  const ringRef = React.useRef<HTMLDivElement>(null);
  const proxyRef = React.useRef<HTMLDivElement>(null);
  const panelRefs = React.useRef<(HTMLDivElement | null)[]>([]);
  const openRef = React.useRef<HTMLButtonElement | HTMLAnchorElement | null>(null);
  const turnRef = React.useRef<(dir: 1 | -1) => void>(() => {});
  const [front, setFront] = React.useState(0);
  const [near, setNear] = React.useState(false);

  // Load the screenshots only when the section gets close.
  React.useEffect(() => {
    const el = stageRef.current;
    if (!el) return;
    const io = new IntersectionObserver((es) => es.some((e) => e.isIntersecting) && setNear(true), { rootMargin: "800px 0px" });
    io.observe(el);
    return () => io.disconnect();
  }, []);

  React.useEffect(() => {
    const stage = stageRef.current;
    const ring = ringRef.current;
    const proxy = proxyRef.current;
    if (!stage || !ring || !proxy) return;
    let cancelled = false;
    let kill = () => {};
    const moving = motionAllowed();

    (async () => {
      const [{ gsap }, { Draggable }, { InertiaPlugin }] = await Promise.all([
        import("gsap"),
        import("gsap/Draggable"),
        import("gsap/InertiaPlugin"),
      ]);
      if (cancelled) return;
      gsap.registerPlugin(Draggable, InertiaPlugin);
      const panels = panelRefs.current.filter((p): p is HTMLDivElement => !!p);
      let rot = 0;

      const layout = () => {
        const w = panels[0]?.offsetWidth ?? 400;
        const radius = Math.round(w / (2 * Math.tan(Math.PI / panels.length))) + 70;
        panels.forEach((p, i) => gsap.set(p, { rotateY: -i * STEP, transformOrigin: `50% 50% ${radius}px`, z: -radius }));
      };
      const shade = () => {
        let best = 0;
        let bestC = -2;
        panels.forEach((p, i) => {
          const c = facing(rot, i);
          if (c > bestC) {
            bestC = c;
            best = i;
          }
          p.style.opacity = (0.12 + 0.88 * Math.pow(Math.max(0, c), 2.2)).toFixed(3);
          // Parallax: the picture slides against the turn, so it reads as deeper than its frame.
          const s = Math.sin(((rot - 180 - i * STEP) * Math.PI) / 180);
          p.style.setProperty("--shift", `${(50 + s * 45).toFixed(2)}%`);
          p.dataset.front = c > 0.97 ? "true" : "false";
        });
        frontRef.current = best;
        setFront(best);
      };
      // Screen readers hear the panel once the ring settles, not every panel that passes during a throw.
      const settled = () => {
        const p = PANELS[frontRef.current];
        setAnnounce(`${p.title}: ${p.note}.`);
      };
      const apply = () => {
        gsap.set(ring, { rotationY: rot });
        shade();
      };
      const fromProxy = () => {
        rot = -Number(gsap.getProperty(proxy, "x")) * DEG_PER_PX;
        apply();
      };
      const pxPerStep = STEP / DEG_PER_PX;

      layout();
      apply();
      const [drag] = Draggable.create(proxy, {
        type: "x",
        trigger: stage,
        inertia: moving,
        dragResistance: 0,
        snap: (x: number) => Math.round(x / pxPerStep) * pxPerStep,
        onDrag: fromProxy,
        onThrowUpdate: fromProxy,
        onThrowComplete: settled,
        onDragEnd() {
          // Without inertia there is no throw to snap: settle on the nearest panel here.
          if (moving) return;
          gsap.set(proxy, { x: Math.round(Number(gsap.getProperty(proxy, "x")) / pxPerStep) * pxPerStep });
          fromProxy();
          settled();
        },
        // A click (no drag) on the front screen opens it; a click on a side screen turns the ring to it.
        onClick(e: PointerEvent) {
          const target = e.target as Node;
          const i = panels.findIndex((p) => p.contains(target));
          if (i < 0) return;
          if (i === frontRef.current) {
            openRef.current?.click();
            return;
          }
          const n = panels.length;
          const d = ((i - frontRef.current + n + n / 2) % n) - n / 2;
          turnRef.current(d > 0 ? 1 : -1);
        },
        cursor: "grab",
        activeCursor: "grabbing",
      });
      turnRef.current = (dir) => {
        const x = Math.round(Number(gsap.getProperty(proxy, "x")) / pxPerStep) * pxPerStep + dir * pxPerStep;
        gsap.to(proxy, {
          x,
          duration: moving ? 0.8 : 0,
          ease: "power3.out",
          onUpdate: fromProxy,
          onComplete: () => {
            fromProxy();
            settled();
          },
        });
      };
      const ro = new ResizeObserver(() => {
        layout();
        apply();
      });
      ro.observe(stage);
      kill = () => {
        ro.disconnect();
        drag.kill();
        gsap.killTweensOf(proxy);
      };
    })().catch((err: unknown) => console.warn("Ring unavailable.", err));

    return () => {
      cancelled = true;
      kill();
    };
  }, []);

  const current = PANELS[front];
  return (
    <SectionFrame {...props} headline="The real app, as students and supervisors see it.">
      <div ref={stageRef} className={styles.ringStage} data-band>
        <div className={styles.ringWrap}>
          <div ref={ringRef} className={styles.ring3d}>
            {PANELS.map((p, i) => (
              <div
                key={p.key}
                ref={(el) => {
                  panelRefs.current[i] = el;
                }}
                className={styles.ringPanel}
                style={
                  near
                    ? ({
                        "--img-light": `url(/landing/ring/${p.key}-light.webp)`,
                        "--img-dark": `url(/landing/ring/${p.key}-dark.webp)`,
                      } as React.CSSProperties)
                    : undefined
                }
                aria-hidden={i !== front}
              >
                <span className={styles.ringCaption}>
                  <b>{p.title}</b> {p.note}
                </span>
              </div>
            ))}
          </div>
        </div>
        <div className={styles.ringVignette} aria-hidden />
        <div ref={proxyRef} className={styles.ringProxy} aria-hidden />
      </div>
      <div className={styles.ringControls}>
        <button type="button" className={styles.ringButton} onClick={() => turnRef.current(-1)} aria-label="Previous screen">
          ←
        </button>
        <button type="button" className={styles.ringButton} onClick={() => turnRef.current(1)} aria-label="Next screen">
          →
        </button>
        <p className={styles.ringNow}>
          {current.title}: {current.note}.
        </p>
        <span className="sr-only" aria-live="polite">
          {announce}
        </span>
        {authed ? (
          <button
            ref={openRef as React.Ref<HTMLButtonElement>}
            type="button"
            className={styles.link}
            aria-label={`Open ${current.title}`}
            onClick={async () => {
              let to: string = current.to;
              if (to.includes("{project}")) {
                const first = await api.projects.list().then((l) => l[0], () => undefined);
                to = first ? to.replace("{project}", String(first.id)) : "/dashboard";
              }
              router.push(to);
            }}
          >
            Open it →
          </button>
        ) : demo ? (
          <TryDemo
            ref={openRef as React.Ref<HTMLButtonElement>}
            className={styles.link}
            role={current.role}
            to={current.to}
            aria-label={`Open ${current.title}`}
          >
            Open it →
          </TryDemo>
        ) : (
          <Link prefetch={false}
            ref={openRef as React.Ref<HTMLAnchorElement>}
            href={current.to.includes("{project}") ? "/login" : `/login?next=${encodeURIComponent(current.to)}`}
            className={styles.link}
            aria-label={`Sign in to open ${current.title}`}
          >
            Sign in to open it →
          </Link>
        )}
      </div>
      <p className={styles.hint}>
        Drag the ring, or use the arrows. Click the front screen to open it{demo && !authed ? ": it opens the read-only demo, no sign-up" : ""}.
      </p>
    </SectionFrame>
  );
}
