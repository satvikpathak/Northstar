/**
 * Layout shared by the login and register pages: the form on the left, and on wide screens a dark panel in the
 * landing's inverted-band style that shows who the user is signing in to work with (the agent registry and the
 * landing's own sentence about how they work together).
 */

import { Logo } from "@/components/logo";
import { ThemeToggle } from "@/components/theme-toggle";
import { AGENTS } from "@/lib/agents";

/** The Mentor's grey would vanish on the panel, so it takes the panel's own ink; the specialists keep their colours. */
function Cursor({ color }: { color?: string }) {
  return (
    <svg viewBox="0 0 18 20" aria-hidden className="mt-0.5 size-4 shrink-0">
      <path
        d="M2 1.5 L2 16.5 L6.2 12.6 L9.2 18.8 L11.9 17.5 L8.9 11.4 L14.6 11.2 Z"
        fill={color ?? "color-mix(in srgb, var(--background) 75%, transparent)"}
        stroke="currentColor"
        strokeOpacity="0.6"
        strokeWidth="1.2"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function AgentsPanel() {
  const agents = Object.values(AGENTS);
  return (
    <aside
      aria-label="The agents"
      className="relative isolate hidden overflow-hidden rounded-[28px] bg-foreground p-10 text-background lg:flex lg:flex-col lg:justify-between xl:p-12"
    >
      <div aria-hidden className="bg-grid absolute inset-0 -z-10 opacity-[0.07] [mask-image:radial-gradient(ellipse_at_top_right,#000,transparent_70%)]" />
      <p
        aria-hidden
        className="font-wordmark text-[clamp(5rem,9vw,8rem)] leading-none text-transparent [-webkit-text-stroke:1.5px_color-mix(in_srgb,var(--background)_45%,transparent)]"
      >
        0{agents.length}
      </p>
      <div className="mt-10">
        <p className="max-w-md text-[clamp(1.15rem,1.6vw,1.45rem)] leading-snug text-balance">
          You talk to one Mentor. It hands specialist work to the other agents, and anything that would change your project comes back as a
          proposal you accept, edit or reject.
        </p>
        <ul className="mt-8 grid gap-3 border-t border-background/15 pt-6">
          {agents.map((a, i) => (
            <li key={a.key} className="motion-enter flex items-start gap-3" style={{ "--i": i + 2 } as React.CSSProperties}>
              <Cursor color={a.key === "mentor" ? undefined : a.hex} />
              <span className="min-w-0 text-sm">
                <span className="font-medium">{a.name}</span>
                <span className="text-background/60"> · {a.role}</span>
              </span>
            </li>
          ))}
        </ul>
      </div>
    </aside>
  );
}

export function AuthShell({ title, subtitle, children, footer }: { title: string; subtitle: string; children: React.ReactNode; footer: React.ReactNode }) {
  return (
    <div className="relative isolate flex min-h-dvh flex-col overflow-x-hidden">
      <header className="relative flex items-start justify-between px-4 pt-5 sm:px-6">
        <Logo className="text-[18px]" />
        <ThemeToggle />
      </header>
      <div className="relative mx-auto grid w-full max-w-6xl flex-1 gap-10 px-4 pt-[9vh] pb-12 sm:px-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)] lg:items-stretch lg:pt-[6vh] xl:gap-16">
        <main className="flex justify-center lg:items-center">
          <div className="w-full max-w-sm">
            <div className="mb-8">
              <h1 className="font-display-tight motion-enter text-[clamp(2.5rem,7vw,3.5rem)]">{title}</h1>
              <p className="motion-enter mt-3 text-sm text-muted-foreground" style={{ "--i": 1 } as React.CSSProperties}>
                {subtitle}
              </p>
            </div>
            <div className="border-t pt-6">{children}</div>
            <div className="mt-6 border-t pt-5 text-sm text-muted-foreground">{footer}</div>
          </div>
        </main>
        <AgentsPanel />
      </div>
    </div>
  );
}
