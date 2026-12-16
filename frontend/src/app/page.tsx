import Link from "next/link";
import { LandingHero, type HeroNavItem, type HeroStat } from "@/components/landing/landing-hero";
import { AGENT_ORDER, AGENTS } from "@/lib/agents";
import { DEMO_ACCOUNTS, DEMO_PASSWORD } from "@/lib/config";

const GITHUB_URL = "https://github.com/satvikpathak/ProjectPilot";
const REFERENCE_URL = "https://www.linkedin.com/posts/rinkitadhana_worked-on-this-landing-page-animation-activity-7537563024732151808-XBEr";

const AGENT_TOOLS: Record<string, string[]> = {
  mentor: ["get_project_state", "delegate"],
  scope: ["get_project_state", "search_papers", "propose_scope"],
  datasets: ["search_hf_datasets", "search_arxiv", "verify_url", "save_dataset_candidate"],
  planner: ["get_project_state", "schedule_milestones", "propose_plan"],
  reviewer: ["get_checklist", "read_submission", "inspect_github_repo", "assess_item"],
};

const LOOP = [
  { label: "Scope", text: "A rough idea becomes a SMART scope with risks and a feasibility score." },
  { label: "Datasets", text: "Real datasets and papers, every link verified, ranked by fit." },
  { label: "Plan", text: "Milestones with dependencies, fitted to the deadline by a CPM scheduler." },
  { label: "Build", text: "The team works. Commits land on GitHub." },
  { label: "Review", text: "Submissions are scored against the faculty checklist, with quoted evidence." },
  { label: "Check-in", text: "Every week the scheduler checks commits against the plan and flags risk." },
  { label: "Nudge", text: "The team gets a clear, specific nudge on its dashboard." },
] as const;

const TOOL_COUNT = new Set(Object.values(AGENT_TOOLS).flat()).size;

/** Counted from the code above, not typed in, so they stay true. */
const STATS: HeroStat[] = [
  { label: "Agents", value: AGENT_ORDER.length },
  { label: "Agent tools", value: TOOL_COUNT },
  { label: "Loop steps", value: LOOP.length },
  { label: "Demo roles", value: DEMO_ACCOUNTS.length },
  { label: "Human approval", value: 100, suffix: "%" },
];

const NAV: HeroNavItem[] = [
  { label: "Agents", href: "#agents" },
  { label: "How it works", href: "#how" },
  { label: "Evaluation", href: "#evaluation" },
  { label: "Faculty", href: "#faculty" },
  { label: "Docs", href: `${GITHUB_URL}/blob/main/docs/ARCHITECTURE.md` },
  { label: "GitHub", href: GITHUB_URL },
  { label: "Sign in", href: "/login" },
];

function Section({ id, index, title, children }: { id: string; index: string; title: string; children: React.ReactNode }) {
  return (
    <section id={id} className="scroll-mt-20 border-t py-16 sm:py-24">
      <div className="grid gap-8 lg:grid-cols-12">
        <div className="lg:col-span-4">
          <p className="label-muted tabular-nums">{index}</p>
          <h2 className="mt-2 font-display-tight text-[clamp(2.4rem,5vw,4.5rem)]">{title}</h2>
        </div>
        <div className="lg:col-span-8">{children}</div>
      </div>
    </section>
  );
}

export default function LandingPage() {
  return (
    <>
      <LandingHero stats={STATS} nav={NAV} githubUrl={GITHUB_URL} />

      <main className="relative z-[2] px-4 sm:px-6 md:pr-[clamp(24px,4vw,72px)] md:pl-[clamp(150px,14vw,240px)]">
        <section id="about" className="scroll-mt-20 py-16 sm:py-24">
          <p className="label-muted">About</p>
          <p className="mt-4 max-w-4xl text-[clamp(1.5rem,3.2vw,2.75rem)] leading-[1.08] font-medium tracking-[-0.025em] text-balance">
            Your final-year project, mentored every week. Five agents refine the scope, find real datasets and papers, plan milestones against the
            deadline and review progress against the faculty checklist. Then they keep checking in on their own.
          </p>
        </section>

        <Section id="agents" index="01" title="Agents">
          <p className="max-w-xl text-[15px] leading-relaxed text-muted-foreground">
            The Mentor answers questions and hands specialist work to four agents. Each has its own prompt, model and tools, all editable live by
            faculty.
          </p>
          <ol className="mt-10 border-b">
            {AGENT_ORDER.map((key, i) => {
              const m = AGENTS[key];
              return (
                <li key={key} className="grid gap-2 border-t py-5 sm:grid-cols-12 sm:gap-6">
                  <span className="label-muted tabular-nums sm:col-span-1">0{i + 1}</span>
                  <div className="sm:col-span-5">
                    <h3 className="flex items-center gap-2 text-lg font-semibold tracking-tight">
                      <span className="size-2 rounded-full" style={{ background: m.hex }} aria-hidden />
                      {m.name}
                    </h3>
                    <p className="mt-1 text-sm text-muted-foreground">{m.role}</p>
                  </div>
                  <p className="font-mono text-[11px] leading-5 text-muted-foreground sm:col-span-6">{AGENT_TOOLS[key].join("  ·  ")}</p>
                </li>
              );
            })}
          </ol>
        </Section>

        <Section id="how" index="02" title="How it works">
          <p className="max-w-xl text-[15px] leading-relaxed text-muted-foreground">
            A scheduler runs a check-in for every active project each week: it reads new commits, compares them with the plan and tells the team
            what to do next. Then the loop returns to Review.
          </p>
          <ol className="mt-10 grid border-t sm:grid-cols-2 lg:grid-cols-4">
            {LOOP.map((step, i) => (
              <li key={step.label} className="border-b py-5 sm:pr-6">
                <p className="label-muted tabular-nums">0{i + 1}</p>
                <h3 className="mt-2 text-base font-semibold tracking-tight">{step.label}</h3>
                <p className="mt-1 text-sm leading-relaxed text-muted-foreground">{step.text}</p>
              </li>
            ))}
          </ol>
        </Section>

        <Section id="evaluation" index="03" title="Evaluation">
          <dl className="grid border-t sm:grid-cols-2">
            {[
              ["Every run is traced", "Thinking, tool calls, delegation, tokens and cost for each agent step, so any run can be replayed and audited."],
              ["Evidence, not vibes", "The Reviewer scores each checklist item and quotes the line of the submission or repository it relied on."],
              ["Verified sources", "The Dataset Scout checks every link before it is saved, and ranks candidates by fit to the scope."],
              ["Budgets enforced", "Runs per hour and spend per project are capped on the server, and every limit is reported to the team."],
            ].map(([t, d]) => (
              <div key={t} className="border-b py-5 sm:pr-8">
                <dt className="text-base font-semibold tracking-tight">{t}</dt>
                <dd className="mt-1 text-sm leading-relaxed text-muted-foreground">{d}</dd>
              </div>
            ))}
          </dl>
        </Section>

        <Section id="faculty" index="04" title="Faculty">
          <p className="max-w-xl text-[15px] leading-relaxed text-muted-foreground">
            Agents propose. The team decides. Anything that changes a project goes through a proposal that shows the current and proposed versions
            side by side. Faculty see every team&apos;s health at a glance and can edit the checklists and the agents themselves.
          </p>
          <div className="mt-10 grid gap-px border bg-border sm:grid-cols-2">
            <div className="bg-background p-5">
              <p className="label-muted">Current · v2</p>
              <p className="mt-3 text-sm">Top-1 accuracy ≥ 85% on held-out signers</p>
              <p className="mt-1.5 text-sm text-muted-foreground line-through">Median caption latency &lt; 400 ms</p>
            </div>
            <div className="bg-background p-5">
              <p className="label-muted">Proposed · v3</p>
              <p className="mt-3 text-sm">Top-1 accuracy ≥ 85% (5-fold signer-independent CV)</p>
              <p className="mt-1.5 text-sm font-medium">Median caption latency &lt; 300 ms</p>
            </div>
          </div>
        </Section>

        <Section id="docs" index="05" title="Try it">
          <p className="max-w-xl text-[15px] leading-relaxed text-muted-foreground">
            Every demo account uses the password <code className="font-mono text-foreground">{DEMO_PASSWORD}</code>.
          </p>
          <dl className="mt-10 grid border-t sm:grid-cols-3">
            {DEMO_ACCOUNTS.map((a) => (
              <div key={a.email} className="border-b py-5 sm:pr-6">
                <dt className="label-muted capitalize">{a.role}</dt>
                <dd className="mt-1 font-mono text-[13px]">{a.email}</dd>
              </div>
            ))}
          </dl>
          <div className="mt-8 flex flex-wrap items-center gap-3 text-sm">
            <Link href="/login" className="inline-flex h-9 items-center rounded-full bg-foreground px-4 text-background transition-opacity hover:opacity-85">
              Sign in to the demo
            </Link>
            <Link href="/register" className="inline-flex h-9 items-center rounded-full border border-foreground/70 px-4 transition-colors hover:bg-foreground hover:text-background">
              Create an account
            </Link>
          </div>
        </Section>

        <footer className="flex flex-col gap-2 border-t py-10 pb-24 text-xs text-muted-foreground sm:flex-row sm:justify-between">
          <p>Final-year project · Neural Networks &amp; Deep Learning, P29: Agentic AI Applications.</p>
          <p>
            Landing animation inspired by{" "}
            <a href={REFERENCE_URL} target="_blank" rel="noreferrer" className="underline underline-offset-2 hover:text-foreground">
              Rinkit Adhana
            </a>
            .
          </p>
        </footer>
      </main>
    </>
  );
}
