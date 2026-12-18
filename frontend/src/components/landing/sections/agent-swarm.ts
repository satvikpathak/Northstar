/**
 * The agents build their own cards. On the How it works band, each of the five agents is a small labelled cursor: the
 * Mentor flies in first and drags a rubber-band selection over its card, the card is built out of its wireframe, and
 * then the Mentor hands the other four cards to the specialists (their cursors leave from the Mentor's cursor, the
 * way the real Mentor delegates), which build theirs the same way and move on.
 *
 * Loaded lazily (only when the band comes near the screen) by agent-cards.tsx, which also decides whether to run it at
 * all: motion allowed and the cards still below the fold. Plain DOM and Web Animations (transform and opacity only),
 * no React and no animation frame loop: when nothing moves, nothing runs.
 *
 * Content is never left hidden: the cards wait in a faint state, never blank; each card is shown at most FAILSAFE ms
 * after it comes into view, at once when anything inside the list takes focus, and all of them when the swarm stops.
 */

export interface SwarmAgent {
  name: string;
  /** Label colour (the agent's colour from lib/agents.ts). */
  color: string;
}

const FLY = 560;
const DRAG = 420;
const REVEAL = 360;
const DELEGATE_STAGGER = 110;
const EXIT = 520;
const FAILSAFE = 2600;

const EASE_OUT = "cubic-bezier(0.16, 1, 0.3, 1)";
const EASE_IN_OUT = "cubic-bezier(0.65, 0, 0.35, 1)";

type Pt = { x: number; y: number };

function el<K extends keyof HTMLElementTagNameMap>(tag: K, style: Partial<CSSStyleDeclaration>, parent?: Element) {
  const n = document.createElement(tag);
  Object.assign(n.style, style);
  parent?.appendChild(n);
  return n;
}

/** A cursor: the arrow in the agent's colour and a name tag, moved by transform only. */
function makeCursor(layer: HTMLElement, agent: SwarmAgent, at: Pt) {
  const root = el("div", { position: "absolute", left: "0", top: "0", willChange: "transform, opacity", opacity: "0", zIndex: "3" }, layer);
  root.innerHTML =
    `<svg width="18" height="20" viewBox="0 0 18 20" style="display:block;filter:drop-shadow(0 2px 3px rgb(0 0 0 / 0.25))">` +
    `<path d="M2 1.5 L2 16.5 L6.2 12.6 L9.2 18.8 L11.9 17.5 L8.9 11.4 L14.6 11.2 Z" fill="${agent.color}" stroke="var(--background)" stroke-width="1.4" stroke-linejoin="round"/></svg>`;
  const tag = el(
    "span",
    {
      position: "absolute",
      left: "14px",
      top: "17px",
      padding: "2px 7px",
      borderRadius: "999px",
      background: agent.color,
      color: "var(--background)",
      font: "500 11px/16px var(--font-funnel), ui-sans-serif, sans-serif",
      whiteSpace: "nowrap",
      boxShadow: "0 4px 10px -4px rgb(0 0 0 / 0.35)",
    },
    root,
  );
  tag.textContent = agent.name;
  let pos = at;
  root.style.transform = `translate(${at.x}px, ${at.y}px)`;
  return {
    root,
    get pos() {
      return pos;
    },
    show() {
      return root.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 180, fill: "forwards" }).finished;
    },
    /** Fly along a gentle curve (a bent midpoint), ease-out. */
    move(to: Pt, duration: number, easing = EASE_OUT, bend = 0.18) {
      const from = pos;
      const dx = to.x - from.x;
      const dy = to.y - from.y;
      const mid = { x: from.x + dx / 2 - dy * bend, y: from.y + dy / 2 + dx * bend };
      pos = to;
      return root.animate(
        [
          { transform: `translate(${from.x}px, ${from.y}px)` },
          { transform: `translate(${mid.x}px, ${mid.y}px)`, offset: 0.5 },
          { transform: `translate(${to.x}px, ${to.y}px)` },
        ],
        { duration, easing, fill: "forwards" },
      ).finished;
    },
    leave(to: Pt) {
      const from = pos;
      pos = to;
      return root.animate(
        [
          { transform: `translate(${from.x}px, ${from.y}px)`, opacity: 1 },
          { transform: `translate(${to.x}px, ${to.y}px)`, opacity: 0 },
        ],
        { duration: EXIT, easing: "cubic-bezier(0.55, 0, 1, 0.45)", fill: "forwards" },
      ).finished;
    },
  };
}

/** Starts the build; if setting it up throws, takes its overlay away again before rethrowing (the caller reveals). */
export function runAgentSwarm(list: HTMLElement, agents: SwarmAgent[]): () => void {
  try {
    return build(list, agents);
  } catch (err) {
    (list.closest("section") ?? list.parentElement)?.querySelectorAll(":scope > [data-agent-swarm]").forEach((n) => n.remove());
    throw err;
  }
}

function build(list: HTMLElement, agents: SwarmAgent[]): () => void {
  const section = list.closest("section") ?? list.parentElement!;
  const cards = [...list.children].filter((c): c is HTMLElement => c instanceof HTMLElement);
  const layer = el("div", { position: "absolute", inset: "0", overflow: "hidden", pointerEvents: "none", zIndex: "2" }, section);
  layer.setAttribute("aria-hidden", "true");
  layer.dataset.agentSwarm = "";
  let stopped = false;
  const timers = new Set<number>();
  const observers: IntersectionObserver[] = [];

  const rel = (r: DOMRect) => {
    const s = section.getBoundingClientRect();
    return { l: r.left - s.left, t: r.top - s.top, w: r.width, h: r.height };
  };

  // A wireframe over each waiting card: dashed outline and three skeleton bars, in the band's own ink.
  const frames = cards.map((card) => {
    const b = rel(card.getBoundingClientRect());
    const f = el(
      "div",
      {
        position: "absolute",
        left: `${b.l}px`,
        top: `${b.t}px`,
        width: `${b.w}px`,
        height: `${b.h}px`,
        borderRadius: "18px",
        border: "1px dashed color-mix(in srgb, var(--foreground) 28%, transparent)",
        padding: "18px",
        display: "flex",
        flexDirection: "column",
        justifyContent: "flex-end",
        gap: "8px",
      },
      layer,
    );
    for (const w of ["22%", "64%", "86%"]) el("span", { display: "block", height: "8px", width: w, borderRadius: "4px", background: "color-mix(in srgb, var(--foreground) 10%, transparent)" }, f);
    return f;
  });

  const reveal = (i: number, quiet = false) => {
    const card = cards[i];
    if (!card || card.dataset.built === "true") return;
    card.dataset.built = "true";
    const f = frames[i];
    if (quiet) f.remove();
    else f.animate([{ opacity: 1 }, { opacity: 0 }], { duration: REVEAL, easing: EASE_OUT, fill: "forwards" }).finished.then(() => f.remove(), () => f.remove());
  };

  const stop = () => {
    if (stopped) return;
    stopped = true;
    timers.forEach((t) => window.clearTimeout(t));
    observers.forEach((o) => o.disconnect());
    cards.forEach((_, i) => reveal(i, true));
    list.removeEventListener("focusin", stop);
    window.removeEventListener("resize", onResize);
    window.removeEventListener("beforeprint", stop);
    layer.remove();
  };
  list.addEventListener("focusin", stop);
  // Positions are measured once; a width change mid-build finishes everything rather than drawing in the wrong place.
  // Height alone changes when a phone's address bar slides in or out while scrolling, which must not end the build.
  const width0 = window.innerWidth;
  const onResize = () => {
    if (window.innerWidth !== width0) stop();
  };
  window.addEventListener("resize", onResize);
  // Printing gets the finished cards and no overlay.
  window.addEventListener("beforeprint", stop);

  /** Resolves when the card is at least half on screen; starts its failsafe then. */
  const inView = (i: number) =>
    new Promise<void>((resolve) => {
      const io = new IntersectionObserver(
        (es) => {
          if (!es.some((e) => e.isIntersecting)) return;
          io.disconnect();
          timers.add(window.setTimeout(() => reveal(i), FAILSAFE));
          resolve();
        },
        { threshold: 0.5 },
      );
      observers.push(io);
      io.observe(cards[i]);
    });

  const corners = (i: number) => {
    const b = rel(cards[i].getBoundingClientRect());
    return { tl: { x: b.l + 6, y: b.t + 6 }, br: { x: b.l + b.w - 8, y: b.t + b.h - 8 }, b };
  };

  /** Rubber-band drag from the card's top-left to its bottom-right, then the card is built. */
  const build = async (i: number, cursor: ReturnType<typeof makeCursor>, color: string) => {
    if (stopped || cards[i].dataset.built === "true") return;
    const { tl, br, b } = corners(i);
    await cursor.move(tl, FLY);
    if (stopped) return;
    const band = el(
      "div",
      {
        position: "absolute",
        left: `${b.l}px`,
        top: `${b.t}px`,
        width: `${b.w}px`,
        height: `${b.h}px`,
        borderRadius: "14px",
        border: `1.5px solid ${color}`,
        background: `color-mix(in srgb, ${color} 9%, transparent)`,
        transformOrigin: "0 0",
        transform: "scale(0)",
        zIndex: "2",
      },
      layer,
    );
    await Promise.all([
      cursor.move(br, DRAG, EASE_IN_OUT, 0),
      band.animate([{ transform: "scale(0.02)" }, { transform: "scale(1)" }], { duration: DRAG, easing: EASE_IN_OUT, fill: "forwards" }).finished,
    ]);
    if (stopped) return;
    reveal(i);
    band.animate([{ opacity: 1 }, { opacity: 0 }], { duration: REVEAL + 120, easing: EASE_OUT, fill: "forwards" }).finished.then(
      () => band.remove(),
      () => band.remove(),
    );
  };

  const offscreen = (from: "left" | "right", y: number): Pt => {
    const s = section.getBoundingClientRect();
    return { x: from === "left" ? -40 : s.width + 40, y };
  };

  void (async () => {
    try {
      const n = Math.min(cards.length, agents.length);
      if (!n) return stop();
      // 1. The Mentor builds its own card.
      await inView(0);
      if (stopped) return;
      const first = corners(0);
      const mentor = makeCursor(layer, agents[0], offscreen("left", first.b.t - 40));
      await mentor.show();
      await build(0, mentor, agents[0].color);
      const handoff = mentor.pos;
      // 2. It delegates: every specialist leaves from the Mentor's cursor (or the right edge if the Mentor's card has
      //    scrolled away, on a phone), builds its card when that card is in view, then moves on.
      const jobs: Promise<void>[] = [];
      for (let i = 1; i < n; i++) {
        jobs.push(
          (async () => {
            await inView(i);
            await new Promise((r) => timers.add(window.setTimeout(r, (i - 1) * DELEGATE_STAGGER)));
            if (stopped) return;
            const top = section.getBoundingClientRect().top + handoff.y;
            const start = top > 0 && top < window.innerHeight ? handoff : offscreen("right", corners(i).b.t - 30);
            const c = makeCursor(layer, agents[i], start);
            await c.show();
            await build(i, c, agents[i].color);
            if (stopped) return;
            const s = section.getBoundingClientRect();
            await c.leave({ x: c.pos.x + 60, y: Math.min(s.height + 30, c.pos.y + 140) });
            c.root.remove();
          })(),
        );
      }
      // The Mentor steps aside once it has handed out the work.
      timers.add(window.setTimeout(() => !stopped && void mentor.leave({ x: mentor.pos.x - 50, y: mentor.pos.y + 120 }), FLY / 2));
      await Promise.all(jobs);
      if (!stopped) timers.add(window.setTimeout(stop, EXIT));
    } catch {
      // An animation was cancelled (the page went away or the swarm stopped): show everything.
      stop();
    }
  })();

  return stop;
}
