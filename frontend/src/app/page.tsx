import Link from "next/link";
import {
  Bell,
  Brain,
  Check,
  CornerDownRight,
  FileCheck2,
  Hammer,
  KeyRound,
  ShieldCheck,
  Sparkles,
  Wrench,
} from "lucide-react";
import { HeaderCta, HeroCta } from "@/components/landing/auth-cta";
import { Logo } from "@/components/logo";
import { ThemeToggle } from "@/components/theme-toggle";
import { AGENT_ORDER, AGENTS } from "@/lib/agents";
import { DEMO_ACCOUNTS, DEMO_PASSWORD } from "@/lib/config";
import { cn } from "@/lib/utils";

const AGENT_TOOLS: Record<string, string[]> = {
  mentor: ["get_project_state", "delegate"],
  scope: ["get_project_state", "search_papers", "propose_scope"],
  datasets: ["search_hf_datasets", "search_arxiv", "verify_url", "save_dataset_candidate"],
  planner: ["get_project_state", "schedule_milestones", "propose_plan"],
  reviewer: ["get_checklist", "read_submission", "inspect_github_repo", "assess_item"],
};

const LOOP = [
  { label: "Scope", agent: "scope", text: "A rough idea becomes a SMART scope with risks and a feasibility score." },
  { label: "Datasets", agent: "datasets", text: "Real datasets and papers, every link verified, ranked by fit." },
  { label: "Plan", agent: "planner", text: "Milestones with dependencies, fitted to the deadline by a CPM scheduler." },
  { label: "Build", agent: null, text: "The team works. Commits land on GitHub." },
  { label: "Review", agent: "reviewer", text: "Submissions are scored against the faculty checklist, with quoted evidence." },
  { label: "Check-in", agent: "mentor", text: "Every week the scheduler checks commits against the plan and flags risk." },
  { label: "Nudge", agent: null, text: "The team gets a clear, specific nudge on its dashboard." },
] as const;

function SectionHeading({ eyebrow, title, children }: { eyebrow: string; title: string; children?: React.ReactNode }) {
  return (
    <div className="mx-auto max-w-2xl text-center">
      <p className="text-xs font-semibold tracking-wider text-primary uppercase">{eyebrow}</p>
      <h2 className="mt-2 text-2xl font-semibold tracking-tight text-balance sm:text-3xl">{title}</h2>
      {children && <p className="mt-3 text-[15px] leading-relaxed text-pretty text-muted-foreground">{children}</p>}
    </div>
  );
}

function MiniAvatar({ agent, className }: { agent: string; className?: string }) {
  const m = AGENTS[agent];
  const Icon = m.icon;
  return (
    <span className={cn("grid size-6 shrink-0 place-items-center rounded-md border", m.bg, m.border, m.text, className)} aria-hidden>
      <Icon className="size-3.5" />
    </span>
  );
}

function ToolLine({ name, detail, ms }: { name: string; detail: string; ms: string }) {
  return (
    <div className="flex items-center gap-2 rounded-md border bg-card/80 px-2 py-1.5 text-[11px]">
      <span className="grid size-4 shrink-0 place-items-center rounded bg-emerald-500/15 text-emerald-600 dark:text-emerald-400">
        <Check className="size-2.5" strokeWidth={3} />
      </span>
      <Wrench className="size-3 shrink-0 text-muted-foreground" />
      <span className="font-mono font-medium">{name}</span>
      <span className="hidden min-w-0 flex-1 truncate font-mono text-muted-foreground sm:block">{detail}</span>
      <span className="ml-auto shrink-0 font-mono text-[10px] text-muted-foreground">{ms}</span>
    </div>
  );
}

/** Static product visual: a mentor trace delegating to the Scope Refiner, and a mini Gantt. */
function ProductVisual() {
  const bars = [
    { k: "M1", t: "Literature & datasets", s: 0, w: 18, done: true, crit: true },
    { k: "M2", t: "Data pipeline", s: 16, w: 24, done: true, crit: true },
    { k: "M3", t: "Model training", s: 38, w: 26, crit: true },
    { k: "M4", t: "Ethics approval", s: 30, w: 18 },
    { k: "M5", t: "Web demo", s: 62, w: 22, crit: true },
    { k: "M6", t: "Report & viva", s: 82, w: 18, crit: true },
  ];
  return (
    <div className="relative mx-auto mt-14 max-w-5xl">
      <div aria-hidden className="absolute -inset-x-8 -top-8 -bottom-8 rounded-[2rem] bg-gradient-to-b from-primary/10 via-violet-500/5 to-transparent blur-2xl" />
      <div className="relative grid gap-4 rounded-2xl border bg-card/70 p-3 shadow-2xl shadow-primary/5 backdrop-blur sm:p-4 lg:grid-cols-5">
        <div className="rounded-xl border bg-background p-4 lg:col-span-3">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <MiniAvatar agent="mentor" />
              <span className="text-sm font-semibold">Mentor</span>
              <span className="font-mono text-[10px] text-muted-foreground">claude-sonnet-5-5</span>
            </div>
            <span className="font-mono text-[10px] text-muted-foreground">27.6k tokens · $0.22</span>
          </div>
          <div className="mb-3 ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-primary px-3 py-2 text-[13px] text-primary-foreground">
            Can you tighten our scope for the evaluation?
          </div>
          <div className="grid gap-2">
            <p className="flex items-start gap-2 text-[11px] text-muted-foreground italic">
              <Brain className="mt-px size-3.5 shrink-0" /> This is a scope change, so I will delegate to the Scope Refiner.
            </p>
            <ToolLine name="get_project_state" detail="scope v2 · M3 in progress" ms="38ms" />
            <div className={cn("rounded-lg border-l-2 pl-3", AGENTS.scope.border)}>
              <p className="flex items-center gap-2 py-1 text-[11px]">
                <CornerDownRight className="size-3.5 text-muted-foreground" />
                <MiniAvatar agent="scope" className="size-5" />
                Delegated to <span className={cn("font-semibold", AGENTS.scope.text)}>Scope Refiner</span>
              </p>
              <div className={cn("mt-1 grid gap-1.5 rounded-lg p-2", AGENTS.scope.bg)}>
                <ToolLine name="search_papers" detail='query: "signer independent evaluation"' ms="0.9s" />
                <ToolLine name="propose_scope" detail="4 SMART objectives · feasibility 81" ms="25ms" />
                <div className="rounded-md border border-primary/30 bg-card p-2.5 ring-1 ring-primary/10">
                  <p className="text-[10px] font-medium tracking-wide text-muted-foreground uppercase">Scope proposal · needs your approval</p>
                  <p className="mt-0.5 text-xs font-medium">Signer-independent evaluation and a 300 ms latency target</p>
                  <div className="mt-2 flex gap-1.5">
                    <span className="inline-flex items-center gap-1 rounded-md bg-success px-2 py-1 text-[11px] font-medium text-white">
                      <Check className="size-3" /> Accept
                    </span>
                    <span className="rounded-md border px-2 py-1 text-[11px]">Edit</span>
                    <span className="rounded-md px-2 py-1 text-[11px] text-muted-foreground">Reject</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
        <div className="flex flex-col gap-4 lg:col-span-2">
          <div className="rounded-xl border bg-background p-4">
            <div className="mb-3 flex items-center justify-between">
              <span className="text-sm font-semibold">Plan</span>
              <span className="flex items-center gap-1.5 text-[10px] text-muted-foreground">
                <span className="h-1.5 w-3 rounded-full bg-primary" /> critical path
              </span>
            </div>
            <div className="relative grid gap-1.5">
              <div aria-hidden className="absolute inset-y-0 left-[46%] w-px bg-red-500/60" />
              {bars.map((b) => (
                <div key={b.k} className="flex items-center gap-2">
                  <span className="w-6 shrink-0 font-mono text-[10px] text-muted-foreground">{b.k}</span>
                  <div className="relative h-4 flex-1">
                    <div
                      className={cn(
                        "absolute inset-y-0 rounded",
                        b.crit ? "bg-primary/80" : "bg-muted-foreground/30",
                        b.done && "opacity-50",
                      )}
                      style={{ left: `${b.s}%`, width: `${b.w}%` }}
                      title={b.t}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>
          <div className="flex items-center gap-4 rounded-xl border bg-background p-4">
            <div className="relative grid size-16 shrink-0 place-items-center">
              <svg viewBox="0 0 36 36" className="size-16 -rotate-90" aria-hidden>
                <circle cx="18" cy="18" r="15" fill="none" strokeWidth="4" className="stroke-muted" />
                <circle cx="18" cy="18" r="15" fill="none" strokeWidth="4" strokeLinecap="round" strokeDasharray="94.2" strokeDashoffset="22.6" className="stroke-emerald-500" />
              </svg>
              <span className="absolute text-base font-semibold tabular-nums">76</span>
            </div>
            <div className="min-w-0">
              <p className="text-sm font-semibold">Midterm review · On track</p>
              <p className="mt-0.5 text-xs text-muted-foreground">6 of 9 checklist items met, each with quoted evidence.</p>
            </div>
          </div>
          <div className="flex items-start gap-3 rounded-xl border bg-background p-4">
            <span className="mt-0.5 grid size-7 shrink-0 place-items-center rounded-lg bg-amber-500/12 text-amber-600 dark:text-amber-400">
              <Bell className="size-3.5" />
            </span>
            <div className="min-w-0">
              <p className="text-sm font-medium">Ethics approval blocks the user study</p>
              <p className="mt-0.5 text-xs text-muted-foreground">Autonomous check-in · Monday 09:00</p>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

export default function LandingPage() {
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="sticky top-0 z-40 border-b border-transparent bg-background/80 backdrop-blur supports-[backdrop-filter]:bg-background/60">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between gap-3 px-4 sm:px-6">
          <Logo />
          <nav aria-label="Sections" className="hidden items-center gap-6 text-[13px] text-muted-foreground md:flex">
            <a href="#agents" className="hover:text-foreground">
              Agents
            </a>
            <a href="#loop" className="hover:text-foreground">
              Autonomy loop
            </a>
            <a href="#approval" className="hover:text-foreground">
              Human in the loop
            </a>
          </nav>
          <div className="flex items-center gap-1.5">
            <ThemeToggle />
            <HeaderCta />
          </div>
        </div>
      </header>

      <main className="flex-1">
        <section className="relative overflow-hidden px-4 pt-16 pb-20 sm:px-6 sm:pt-24">
          <div aria-hidden className="pointer-events-none absolute inset-0 bg-grid [mask-image:radial-gradient(ellipse_at_top,black_25%,transparent_70%)]" />
          <div aria-hidden className="pointer-events-none absolute -top-32 left-1/2 h-96 w-[48rem] max-w-full -translate-x-1/2 rounded-full bg-primary/15 blur-3xl" />
          <div className="relative mx-auto max-w-3xl text-center">
            <p className="mx-auto inline-flex items-center gap-1.5 rounded-full border bg-card/80 px-3 py-1 text-xs text-muted-foreground shadow-xs">
              <Sparkles className="size-3.5 text-primary" /> Five agents. One autonomous project mentor.
            </p>
            <h1 className="mt-6 text-4xl font-semibold tracking-tight text-balance sm:text-5xl md:text-6xl">
              Your final-year project, <span className="bg-gradient-to-r from-primary to-violet-500 bg-clip-text text-transparent">mentored every week</span>
            </h1>
            <p className="mx-auto mt-5 max-w-2xl text-base leading-relaxed text-pretty text-muted-foreground sm:text-lg">
              ProjectPilot refines your scope, finds real datasets and papers, plans milestones against your deadline, and reviews your progress against
              the faculty checklist. Then it keeps checking in on its own.
            </p>
            <div className="mt-8">
              <HeroCta />
            </div>
          </div>
          <ProductVisual />
        </section>

        <section id="agents" className="scroll-mt-16 border-t bg-muted/30 px-4 py-20 sm:px-6">
          <SectionHeading eyebrow="The agents" title="A mentor that delegates to specialists">
            The Mentor answers your questions and hands specialist work to four agents. Each one has its own prompt, model and tools, all editable live by
            faculty.
          </SectionHeading>
          <div className="mx-auto mt-12 grid max-w-6xl gap-4 sm:grid-cols-2 lg:grid-cols-5">
            {AGENT_ORDER.map((key) => {
              const m = AGENTS[key];
              const Icon = m.icon;
              return (
                <div key={key} className="flex flex-col rounded-xl border bg-card p-5 shadow-xs">
                  <span className={cn("grid size-10 place-items-center rounded-xl border", m.bg, m.border, m.text)}>
                    <Icon className="size-5" />
                  </span>
                  <h3 className="mt-4 text-sm font-semibold">{m.name}</h3>
                  <p className="mt-1.5 flex-1 text-[13px] leading-relaxed text-muted-foreground">{m.role}</p>
                  <div className="mt-4 flex flex-wrap gap-1">
                    {AGENT_TOOLS[key].map((t) => (
                      <code key={t} className="rounded bg-muted px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
                        {t}
                      </code>
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        <section id="loop" className="scroll-mt-16 border-t px-4 py-20 sm:px-6">
          <SectionHeading eyebrow="Autonomy loop" title="It doesn't wait to be asked">
            A scheduler runs a check-in for every active project each week: it reads new commits, compares them with the plan and tells the team what to do
            next.
          </SectionHeading>
          <ol className="relative mx-auto mt-12 grid max-w-6xl gap-3 sm:grid-cols-2 lg:grid-cols-7">
            {LOOP.map((step, i) => {
              const m = step.agent ? AGENTS[step.agent] : null;
              const Icon = m ? m.icon : step.label === "Build" ? Hammer : Bell;
              return (
                <li key={step.label} className="relative flex flex-col rounded-xl border bg-card p-4 shadow-xs">
                  <div className="flex items-center gap-2">
                    <span className={cn("grid size-8 place-items-center rounded-lg border", m ? cn(m.bg, m.border, m.text) : "bg-muted text-muted-foreground")}>
                      <Icon className="size-4" />
                    </span>
                    <span className="font-mono text-[10px] text-muted-foreground">0{i + 1}</span>
                  </div>
                  <h3 className="mt-3 text-sm font-semibold">{step.label}</h3>
                  <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{step.text}</p>
                </li>
              );
            })}
          </ol>
          <p className="mx-auto mt-6 max-w-xl text-center text-xs text-muted-foreground">
            ...and back to Review. Every agent step, tool call and token is traced, so you can open any run and see exactly what happened.
          </p>
        </section>

        <section id="approval" className="scroll-mt-16 border-t bg-muted/30 px-4 py-20 sm:px-6">
          <div className="mx-auto grid max-w-6xl items-center gap-10 lg:grid-cols-2">
            <div>
              <p className="text-xs font-semibold tracking-wider text-primary uppercase">Human in the loop</p>
              <h2 className="mt-2 text-2xl font-semibold tracking-tight text-balance sm:text-3xl">Agents propose. Your team decides.</h2>
              <p className="mt-3 text-[15px] leading-relaxed text-muted-foreground">
                Anything that changes your project goes through a proposal. You see the current and proposed versions side by side, edit them, and
                accept or reject. Nothing is overwritten behind your back.
              </p>
              <ul className="mt-6 grid gap-3 text-sm">
                {[
                  { icon: ShieldCheck, t: "Scope and plan changes always wait for approval" },
                  { icon: FileCheck2, t: "Reviews quote evidence for every checklist item" },
                  { icon: Brain, t: "Live trace of thinking, tool calls and delegation" },
                ].map(({ icon: I, t }) => (
                  <li key={t} className="flex items-center gap-3">
                    <span className="grid size-7 place-items-center rounded-lg bg-primary/10 text-primary">
                      <I className="size-3.5" />
                    </span>
                    {t}
                  </li>
                ))}
              </ul>
            </div>
            <div className="grid gap-3 rounded-2xl border bg-card p-4 shadow-sm sm:grid-cols-2">
              <div className="rounded-lg border p-3">
                <p className="text-[10px] font-medium tracking-wide text-muted-foreground uppercase">Current · v2</p>
                <p className="mt-2 text-xs leading-relaxed">Top-1 accuracy ≥ 85% on held-out signers</p>
                <p className="mt-1.5 text-xs leading-relaxed text-muted-foreground line-through decoration-red-500/60">Median caption latency &lt; 400 ms</p>
              </div>
              <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-3">
                <p className="text-[10px] font-medium tracking-wide text-emerald-700 uppercase dark:text-emerald-400">Proposed · v3</p>
                <p className="mt-2 text-xs leading-relaxed">Top-1 accuracy ≥ 85% (5-fold signer-independent CV)</p>
                <p className="mt-1.5 text-xs leading-relaxed text-emerald-700 dark:text-emerald-400">Median caption latency &lt; 300 ms</p>
              </div>
              <div className="flex flex-wrap gap-2 sm:col-span-2">
                <span className="inline-flex items-center gap-1 rounded-md bg-success px-2.5 py-1.5 text-xs font-medium text-white">
                  <Check className="size-3.5" /> Accept
                </span>
                <span className="rounded-md border px-2.5 py-1.5 text-xs">Edit first</span>
                <span className="rounded-md px-2.5 py-1.5 text-xs text-muted-foreground">Reject</span>
              </div>
            </div>
          </div>
        </section>

        <section className="border-t px-4 py-20 sm:px-6">
          <div className="mx-auto max-w-3xl rounded-2xl border bg-card p-6 text-center shadow-sm sm:p-10">
            <span className="mx-auto grid size-10 place-items-center rounded-xl bg-primary/10 text-primary">
              <KeyRound className="size-5" />
            </span>
            <h2 className="mt-4 text-xl font-semibold tracking-tight sm:text-2xl">Try it with a demo account</h2>
            <p className="mt-2 text-sm text-muted-foreground">
              Every account uses the password <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-[13px] text-foreground">{DEMO_PASSWORD}</code>
            </p>
            <ul className="mx-auto mt-6 grid max-w-xl gap-2 sm:grid-cols-3">
              {DEMO_ACCOUNTS.map((a) => (
                <li key={a.email} className="rounded-lg border bg-background px-3 py-2.5">
                  <p className="text-xs font-medium capitalize">{a.role}</p>
                  <p className="mt-0.5 truncate font-mono text-[11px] text-muted-foreground">{a.email}</p>
                </li>
              ))}
            </ul>
            <div className="mt-6">
              <HeroCta />
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t px-4 py-8 sm:px-6">
        <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-3 text-xs text-muted-foreground sm:flex-row">
          <Logo className="text-sm text-foreground" />
          <p className="text-center sm:text-right">
            Final-year project · Neural Networks &amp; Deep Learning, P29: Agentic AI Applications - Autonomous Academic Project Mentor.{" "}
            <Link prefetch={false} href="/login" className="underline-offset-4 hover:text-foreground hover:underline">
              Log in
            </Link>
          </p>
        </div>
      </footer>
    </div>
  );
}
