/* In-browser mock backend used only when NEXT_PUBLIC_MOCK=1. Mirrors docs/API.md. */
import { ApiError, type RequestOptions } from "../api";
import { getToken } from "../token";
import type {
  AgentConfig,
  AgentEvent,
  AgentRun,
  AgentStep,
  ChecklistInput,
  DatasetCandidate,
  FacultyProjectRow,
  Milestone,
  Nudge,
  PlanPayload,
  Project,
  ProjectDetail,
  ProjectInput,
  ProjectSummary,
  Proposal,
  Review,
  ReviewItem,
  RunDetail,
  ScopeFields,
  ScopeVersion,
  Submission,
  UsageStats,
  User,
} from "../types";
import * as fx from "./fixtures";
import { d } from "./fixtures";

const clone = <T>(v: T): T => JSON.parse(JSON.stringify(v)) as T;

const db = {
  users: clone(fx.users),
  members: clone(fx.members),
  projects: clone(fx.projects),
  scopes: clone(fx.scopeVersions),
  proposals: clone(fx.proposals),
  milestones: clone(fx.milestones),
  datasets: clone(fx.datasets),
  papers: clone(fx.papers),
  checklists: clone(fx.checklists),
  submissions: clone(fx.submissions),
  reviews: clone(fx.reviews),
  nudges: clone(fx.nudges),
  runs: clone(fx.runs),
  steps: clone(fx.steps),
  chat: clone(fx.chat),
  agents: clone(fx.agentConfigs),
};

/** Hourly agent runs per user shown on the mock landing page; the real value is backend `max_runs_per_hour_per_user`. */
const MOCK_RUNS_PER_HOUR = 30;

let seq = 5000;
const nextId = () => ++seq;
const now = () => new Date().toISOString();

function sleep(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const t = setTimeout(resolve, ms);
    signal?.addEventListener("abort", () => {
      clearTimeout(t);
      reject(new DOMException("Aborted", "AbortError"));
    });
  });
}

function fail(status: number, detail: string): never {
  throw new ApiError(status, detail, { detail });
}

function currentUser(): User {
  const token = getToken();
  const email = token?.startsWith("mock:") ? token.slice(5) : null;
  const user = db.users.find((u) => u.email === email);
  if (!user) fail(401, "Not authenticated");
  const { password: _pw, ...rest } = user;
  return rest;
}

function canSee(user: User, project: Project): boolean {
  return user.role !== "student" || project.owner_id === user.id || (db.members[project.id] ?? []).includes(user.id);
}

function getProject(id: number): Project {
  const user = currentUser();
  const project = db.projects.find((p) => p.id === id);
  if (!project || !canSee(user, project)) fail(404, "Project not found");
  return project;
}

function progress(projectId: number): number {
  const ms = db.milestones.filter((m) => m.project_id === projectId);
  const total = ms.reduce((s, m) => s + Math.max(1, m.effort_hours), 0);
  if (!total) return 0;
  const done = ms.filter((m) => m.status === "done").reduce((s, m) => s + Math.max(1, m.effort_hours), 0);
  const partial = ms.filter((m) => m.status === "in_progress").reduce((s, m) => s + Math.max(1, m.effort_hours) * 0.4, 0);
  return Math.round(((done + partial) / total) * 100);
}

function latestScope(projectId: number): ScopeVersion | null {
  const list = db.scopes.filter((s) => s.project_id === projectId).sort((a, b) => b.version - a.version);
  return list.find((s) => s.accepted) ?? list[0] ?? null;
}

function nextMilestone(projectId: number) {
  const next = db.milestones
    .filter((m) => m.project_id === projectId && m.status !== "done")
    .sort((a, b) => a.due_date.localeCompare(b.due_date))[0];
  return next ? { id: next.id, key: next.key, title: next.title, due_date: next.due_date, status: next.status } : null;
}

function publicUser(id: number): User {
  const u = db.users.find((x) => x.id === id);
  return u ? { id: u.id, email: u.email, name: u.name, role: u.role } : { id, email: "", name: `User ${id}`, role: "student" };
}

function summary(p: Project): ProjectSummary {
  return {
    id: p.id,
    owner_id: p.owner_id,
    title: p.title,
    course: p.course,
    status: p.status,
    health: p.health,
    start_date: p.start_date,
    deadline: p.deadline,
    progress_pct: progress(p.id),
    next_milestone: nextMilestone(p.id),
    open_nudges: db.nudges.filter((n) => n.project_id === p.id && !n.read).length,
  };
}

function detail(p: Project): ProjectDetail {
  const reviews = db.reviews
    .filter((r) => r.project_id === p.id && r.status === "done")
    .sort((a, b) => b.created_at.localeCompare(a.created_at));
  const checklist = db.checklists.find((c) => c.id === p.checklist_id) ?? null;
  return {
    ...p,
    progress_pct: progress(p.id),
    next_milestone: nextMilestone(p.id),
    owner: publicUser(p.owner_id),
    members: (db.members[p.id] ?? []).filter((id) => id !== p.owner_id).map(publicUser),
    checklist: checklist ? { id: checklist.id, slug: checklist.slug, name: checklist.name } : null,
    scope: latestScope(p.id),
    milestones: db.milestones.filter((m) => m.project_id === p.id).sort((a, b) => a.start_date.localeCompare(b.start_date)),
    datasets: db.datasets.filter((x) => x.project_id === p.id),
    papers: db.papers.filter((x) => x.project_id === p.id),
    latest_review: reviews[0] ?? null,
    nudges: db.nudges.filter((n) => n.project_id === p.id).sort((a, b) => b.created_at.localeCompare(a.created_at)),
    pending_proposals: db.proposals.filter((x) => x.project_id === p.id && x.status === "draft"),
  };
}

function applyProposal(proposal: Proposal, payload?: unknown) {
  const project = getProject(proposal.project_id);
  if (proposal.kind === "scope") {
    const fields = (payload ?? proposal.payload) as ScopeFields;
    const version = Math.max(0, ...db.scopes.filter((s) => s.project_id === project.id).map((s) => s.version)) + 1;
    const created: ScopeVersion = {
      ...fields,
      id: nextId(),
      project_id: project.id,
      version,
      accepted: true,
      created_by: "agent",
      created_at: now(),
    };
    db.scopes.push(created);
    project.status = project.status === "ideation" ? "scoped" : project.status;
    return created;
  }
  const plan = (payload ?? proposal.payload) as PlanPayload;
  const old = db.milestones.filter((m) => m.project_id === project.id);
  db.milestones = db.milestones.filter((m) => m.project_id !== project.id);
  const created: Milestone[] = plan.milestones.map((m) => {
    const prev = old.find((o) => o.key === m.key);
    return {
      ...m,
      id: nextId(),
      project_id: project.id,
      status: prev?.status ?? "todo",
      completed_at: prev?.completed_at ?? null,
    };
  });
  db.milestones.push(...created);
  if (project.status === "ideation" || project.status === "scoped") project.status = "planned";
  return created;
}

type Handler = (m: RegExpMatchArray, opts: RequestOptions) => unknown;
const routes: [string, RegExp, Handler][] = [];
const route = (method: string, pattern: string, handler: Handler) =>
  routes.push([method, new RegExp(`^${pattern.replace(/:\w+/g, "([^/]+)")}$`), handler]);

/* ---------- auth ---------- */
route("GET", "/health", () => ({ status: "ok", demo: true }));

/* ---------- public landing facts (GET /api/public/*), counted from the mock data ---------- */
route("GET", "/public/stats", () => ({
  tests: null, // no build-time test count in mock mode: the landing page shows its placeholder
  tests_counted_at: null,
  tools: fx.tools.length,
  approval_tools: fx.tools.filter((t) => t.requires_approval).length,
  checklist_items: db.checklists.reduce((s, c) => s + c.items.length, 0),
  checklists: db.checklists.length,
  runs_per_hour: MOCK_RUNS_PER_HOUR,
}));
route("GET", "/public/agents", () => {
  const approval = new Set(fx.tools.filter((t) => t.requires_approval).map((t) => t.name));
  const agents = db.agents
    .filter((a) => a.enabled)
    .map((a) => ({ key: a.key, name: a.name, tagline: a.description, does: a.description, approval: a.tools.some((t) => approval.has(t)), example: null }));
  return { count: agents.length, agents };
});

route("POST", "/auth/login", (_m, { body }) => {
  const { email, password } = body as { email: string; password: string };
  const user = db.users.find((u) => u.email.toLowerCase() === email.trim().toLowerCase());
  if (!user || user.password !== password) fail(401, "Invalid email or password");
  const { password: _pw, ...rest } = user;
  return { token: `mock:${user.email}`, user: rest };
});
route("POST", "/demo/session", (_m, { body }) => {
  const role = (body as { role?: User["role"] } | undefined)?.role ?? "student";
  const user = db.users.find((u) => u.role === role) ?? db.users[0];
  const { password: _pw, ...rest } = user;
  return { token: `mock:${user.email}`, user: { ...rest, demo: true } };
});
route("POST", "/auth/register", (_m, { body }) => {
  const input = body as { email: string; name: string; password: string; role?: User["role"] };
  if (db.users.some((u) => u.email === input.email)) fail(409, "An account with this email already exists");
  if (input.password.length < 8) fail(422, "Password must be at least 8 characters");
  const user = { id: nextId(), email: input.email, name: input.name, role: input.role ?? "student", password: input.password };
  db.users.push(user);
  const { password: _pw, ...rest } = user;
  return { token: `mock:${user.email}`, user: rest };
});
route("GET", "/auth/me", () => currentUser());

/* ---------- projects ---------- */
route("GET", "/projects", () => {
  const user = currentUser();
  return db.projects.filter((p) => canSee(user, p)).map(summary);
});
route("POST", "/projects", (_m, { body }) => {
  const user = currentUser();
  const input = body as ProjectInput;
  if (!input.title?.trim()) fail(422, "title: Field required");
  const project: Project = {
    id: nextId(),
    owner_id: user.id,
    title: input.title,
    idea: input.idea,
    course: input.course ?? "",
    domain: input.domain ?? "",
    team_size: input.team_size ?? 1,
    weekly_hours: input.weekly_hours ?? 8,
    start_date: input.start_date,
    deadline: input.deadline,
    github_url: input.github_url ?? null,
    checklist_id: input.checklist_id ?? 1,
    status: "ideation",
    health: "unknown",
    last_checkin_at: null,
    created_at: now(),
    updated_at: now(),
  };
  db.projects.push(project);
  return project;
});
route("GET", "/projects/:id", (m) => detail(getProject(Number(m[1]))));
route("PATCH", "/projects/:id", (m, { body }) => {
  const p = getProject(Number(m[1]));
  Object.assign(p, body as object, { updated_at: now() });
  return p;
});
route("DELETE", "/projects/:id", (m) => {
  const p = getProject(Number(m[1]));
  const user = currentUser();
  if (p.owner_id !== user.id && user.role !== "admin") fail(403, "Only the project owner or an admin can delete it");
  db.projects = db.projects.filter((x) => x.id !== p.id);
});
route("POST", "/projects/:id/duplicate", (m) => {
  const src = getProject(Number(m[1]));
  const user = currentUser();
  const suffix = " (copy)";
  const copy: Project = {
    ...clone(src),
    id: nextId(),
    owner_id: user.id,
    title: src.title.slice(0, 200 - suffix.length).trimEnd() + suffix,
    health: "unknown",
    last_checkin_at: null,
    created_at: now(),
    updated_at: now(),
  };
  db.projects.push(copy);
  const scopes = db.scopes.filter((v) => v.project_id === src.id);
  const scope = scopes.sort((a, b) => Number(b.accepted) - Number(a.accepted) || b.version - a.version)[0];
  if (scope) db.scopes.push({ ...clone(scope), id: nextId(), project_id: copy.id, version: 1 });
  for (const ms of db.milestones.filter((x) => x.project_id === src.id)) db.milestones.push({ ...clone(ms), id: nextId(), project_id: copy.id });
  for (const ds of db.datasets.filter((x) => x.project_id === src.id)) db.datasets.push({ ...clone(ds), id: nextId(), project_id: copy.id });
  for (const pp of db.papers.filter((x) => x.project_id === src.id)) db.papers.push({ ...clone(pp), id: nextId(), project_id: copy.id });
  return copy;
});
/* ---------- your own model API key: the offline mock has none, so agent actions use the mock script ---------- */
route("GET", "/account/ai-key", () => ({ storage_configured: false, key: null }));
route("GET", "/account/ai-providers", () => []);

/* ---------- your account: export and deletion (GET/DELETE /api/account) ---------- */
route("GET", "/account/export", () => {
  const user = currentUser();
  const owned = db.projects.filter((p) => p.owner_id === user.id);
  return { format: "projectpilot-export/1", user, projects: owned.map((project) => ({ project })) };
});
route("DELETE", "/account", (_m, { body }) => {
  const user = currentUser();
  const stored = db.users.find((u) => u.id === user.id);
  if (!stored || stored.password !== (body as { password?: string })?.password) fail(403, "Password is incorrect");
  if (user.role === "admin" && db.users.filter((u) => u.role === "admin").length <= 1) fail(409, "The last admin account cannot be deleted");
  db.projects = db.projects.filter((p) => p.owner_id !== user.id);
  db.users = db.users.filter((u) => u.id !== user.id);
});
route("POST", "/projects/:id/members", (m, { body }) => {
  const p = getProject(Number(m[1]));
  const user = db.users.find((u) => u.email === (body as { email: string }).email);
  if (!user) fail(404, "No user with that email");
  db.members[p.id] = [...(db.members[p.id] ?? []), user.id];
  return { ok: true };
});

/* ---------- scope ---------- */
route("GET", "/projects/:id/scope", (m) => {
  const p = getProject(Number(m[1]));
  return db.scopes.filter((s) => s.project_id === p.id).sort((a, b) => b.version - a.version);
});
route("POST", "/projects/:id/scope", (m, { body }) => {
  const p = getProject(Number(m[1]));
  const version = Math.max(0, ...db.scopes.filter((s) => s.project_id === p.id).map((s) => s.version)) + 1;
  const created: ScopeVersion = { ...(body as ScopeFields), id: nextId(), project_id: p.id, version, accepted: true, created_by: "user", created_at: now() };
  db.scopes.push(created);
  if (p.status === "ideation") p.status = "scoped";
  return created;
});
route("POST", "/projects/:id/scope/:vid/accept", (m) => {
  getProject(Number(m[1]));
  const v = db.scopes.find((s) => s.id === Number(m[2]));
  if (!v) fail(404, "Scope version not found");
  v.accepted = true;
  return v;
});

/* ---------- datasets & papers ---------- */
route("GET", "/projects/:id/datasets", (m) => db.datasets.filter((x) => x.project_id === getProject(Number(m[1])).id));
route("PATCH", "/projects/:id/datasets/:did", (m, { body }) => {
  getProject(Number(m[1]));
  const ds = db.datasets.find((x) => x.id === Number(m[2]));
  if (!ds) fail(404, "Dataset not found");
  ds.status = (body as { status: DatasetCandidate["status"] }).status;
  return ds;
});
route("DELETE", "/projects/:id/datasets/:did", (m) => {
  getProject(Number(m[1]));
  db.datasets = db.datasets.filter((x) => x.id !== Number(m[2]));
});
route("GET", "/projects/:id/papers", (m) => db.papers.filter((x) => x.project_id === getProject(Number(m[1])).id));
route("DELETE", "/projects/:id/papers/:pid", (m) => {
  getProject(Number(m[1]));
  db.papers = db.papers.filter((x) => x.id !== Number(m[2]));
});

/* ---------- plan ---------- */
route("GET", "/projects/:id/milestones", (m) =>
  db.milestones.filter((x) => x.project_id === getProject(Number(m[1])).id).sort((a, b) => a.start_date.localeCompare(b.start_date)),
);
route("PATCH", "/projects/:id/milestones/:mid", (m, { body }) => {
  getProject(Number(m[1]));
  const ms = db.milestones.find((x) => x.id === Number(m[2]));
  if (!ms) fail(404, "Milestone not found");
  Object.assign(ms, body as object);
  ms.completed_at = ms.status === "done" ? (ms.completed_at ?? now()) : null;
  return ms;
});
route("GET", "/projects/:id/plan.ics", (m) => {
  const p = getProject(Number(m[1]));
  const fmt = (s: string) => s.replace(/-/g, "");
  const events = db.milestones
    .filter((x) => x.project_id === p.id)
    .map(
      (x) =>
        `BEGIN:VEVENT\r\nUID:pp-${x.id}@projectpilot\r\nDTSTAMP:${now().replace(/[-:]/g, "").slice(0, 15)}Z\r\nDTSTART;VALUE=DATE:${fmt(x.start_date)}\r\nDTEND;VALUE=DATE:${fmt(x.due_date)}\r\nSUMMARY:${x.key} ${x.title}\r\nEND:VEVENT`,
    );
  return `BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//ProjectPilot//EN\r\n${events.join("\r\n")}\r\nEND:VCALENDAR\r\n`;
});

/* ---------- proposals ---------- */
route("GET", "/projects/:id/proposals", (m, { query }) => {
  const p = getProject(Number(m[1]));
  return db.proposals.filter((x) => x.project_id === p.id && (!query?.status || x.status === query.status));
});
route("POST", "/projects/:id/proposals/:pid/accept", (m, { body }) => {
  getProject(Number(m[1]));
  const prop = db.proposals.find((x) => x.id === Number(m[2]));
  if (!prop) fail(404, "Proposal not found");
  if (prop.status !== "draft") fail(409, `Proposal already ${prop.status}`);
  const result = applyProposal(prop, (body as { payload?: unknown } | undefined)?.payload);
  prop.status = "accepted";
  prop.decided_at = now();
  prop.decided_by = currentUser().id;
  return result;
});
route("POST", "/projects/:id/proposals/:pid/reject", (m) => {
  getProject(Number(m[1]));
  const prop = db.proposals.find((x) => x.id === Number(m[2]));
  if (!prop) fail(404, "Proposal not found");
  prop.status = "rejected";
  prop.decided_at = now();
  return prop;
});

/* ---------- checklists ---------- */
const needStaff = () => {
  if (currentUser().role === "student") fail(403, "Faculty or admin only");
};
route("GET", "/checklists", () => db.checklists);
route("GET", "/checklists/:cid", (m) => db.checklists.find((c) => c.id === Number(m[1])) ?? fail(404, "Checklist not found"));
route("POST", "/checklists", (_m, { body }) => {
  needStaff();
  const input = body as ChecklistInput;
  if (db.checklists.some((c) => c.slug === input.slug)) fail(409, "Slug already exists");
  const c = { ...input, id: nextId(), is_default: false, updated_at: now() };
  db.checklists.push(c);
  return c;
});
route("PUT", "/checklists/:cid", (m, { body }) => {
  needStaff();
  const c = db.checklists.find((x) => x.id === Number(m[1]));
  if (!c) fail(404, "Checklist not found");
  Object.assign(c, body as object, { updated_at: now() });
  return c;
});
route("DELETE", "/checklists/:cid", (m) => {
  if (currentUser().role !== "admin") fail(403, "Admin only");
  db.checklists = db.checklists.filter((x) => x.id !== Number(m[1]));
});

/* ---------- submissions & reviews ---------- */
route("POST", "/projects/:id/submissions", (m, { form }) => {
  const p = getProject(Number(m[1]));
  if (!form) fail(422, "Expected multipart form");
  const file = form.get("file");
  const kind = String(form.get("kind")) as Submission["kind"];
  const sub: Submission = {
    id: nextId(),
    project_id: p.id,
    milestone_id: form.get("milestone_id") ? Number(form.get("milestone_id")) : null,
    stage: String(form.get("stage") ?? "any"),
    kind,
    title: String(form.get("title") || (file instanceof File ? file.name : form.get("url") || "Pasted text")),
    url: form.get("url") ? String(form.get("url")) : null,
    has_file: file instanceof File,
    text_chars: String(form.get("text") ?? "").length,
    text_preview: String(form.get("text") ?? "").slice(0, 500),
    text: String(form.get("text") ?? ""),
    created_by: currentUser().id,
    created_at: now(),
  };
  db.submissions.push(sub);
  return sub;
});
route("GET", "/projects/:id/submissions", (m) =>
  db.submissions.filter((x) => x.project_id === getProject(Number(m[1])).id).map(({ text: _text, ...rest }) => rest),
);
route("GET", "/projects/:id/reviews", (m) =>
  db.reviews.filter((x) => x.project_id === getProject(Number(m[1])).id).sort((a, b) => b.created_at.localeCompare(a.created_at)),
);
route("GET", "/reviews/:rid", (m) => {
  const r = db.reviews.find((x) => x.id === Number(m[1]));
  if (!r) fail(404, "Review not found");
  getProject(r.project_id);
  return r;
});

/* ---------- chat, runs, nudges ---------- */
route("GET", "/projects/:id/chat", (m) => db.chat.filter((x) => x.project_id === getProject(Number(m[1])).id));
route("GET", "/projects/:id/runs", (m) => {
  const p = getProject(Number(m[1]));
  const list = db.runs.filter((r) => r.project_id === p.id).sort((a, b) => b.started_at.localeCompare(a.started_at));
  return {
    runs: list,
    totals: {
      runs: list.length,
      input_tokens: list.reduce((s, r) => s + r.input_tokens, 0),
      output_tokens: list.reduce((s, r) => s + r.output_tokens, 0),
      cost_usd: list.reduce((s, r) => s + r.cost_usd, 0),
    },
  };
});
route("GET", "/runs/:rid", (m): RunDetail => {
  const r = db.runs.find((x) => x.id === Number(m[1]));
  if (!r) fail(404, "Run not found");
  if (r.project_id) getProject(r.project_id);
  return {
    ...r,
    steps: db.steps.filter((s) => s.run_id === r.id).sort((a, b) => a.idx - b.idx),
    children: db.runs.filter((c) => c.parent_run_id === r.id),
  };
});
route("POST", "/projects/:id/checkin", (m) => {
  const p = getProject(Number(m[1]));
  const n: Nudge = {
    id: nextId(),
    project_id: p.id,
    kind: "checkin",
    health: p.health === "unknown" ? "on_track" : p.health,
    title: "Check-in: 3 new commits, next milestone on schedule",
    body: "3 commits since the last check-in. The next milestone is due in 8 days and progress looks consistent with the plan.",
    data: { commits: 3 },
    read: false,
    created_at: now(),
  };
  db.nudges.push(n);
  p.last_checkin_at = now();
  db.runs.push({ ...db.runs[4], id: nextId(), project_id: p.id, started_at: now(), finished_at: now(), task: "On-demand check-in" });
  return n;
});
route("GET", "/projects/:id/nudges", (m) => db.nudges.filter((x) => x.project_id === getProject(Number(m[1])).id));
route("PATCH", "/projects/:id/nudges/:nid", (m, { body }) => {
  getProject(Number(m[1]));
  const n = db.nudges.find((x) => x.id === Number(m[2]));
  if (!n) fail(404, "Nudge not found");
  n.read = (body as { read: boolean }).read;
  return n;
});

/* ---------- admin, faculty, stats ---------- */
route("GET", "/admin/agents", () => db.agents);
route("PUT", "/admin/agents/:key", (m, { body }) => {
  needStaff();
  const a = db.agents.find((x) => x.key === m[1]);
  if (!a) fail(404, "Agent not found");
  Object.assign(a, body as Partial<AgentConfig>, { updated_at: now() });
  return a;
});
route("POST", "/admin/agents/:key/reset", (m) => {
  if (currentUser().role !== "admin") fail(403, "Admin only");
  const i = db.agents.findIndex((x) => x.key === m[1]);
  const seed = fx.agentConfigs.find((x) => x.key === m[1]);
  if (i < 0 || !seed) fail(404, "Agent not found");
  db.agents[i] = { ...clone(seed), updated_at: now() };
  return db.agents[i];
});
route("GET", "/admin/tools", () => fx.tools);
route("GET", "/faculty/overview", (): FacultyProjectRow[] => {
  needStaff();
  return db.projects.map((p) => {
    const ids = new Set([p.owner_id, ...(db.members[p.id] ?? [])]);
    const last = db.reviews.filter((r) => r.project_id === p.id && r.status === "done").sort((a, b) => b.created_at.localeCompare(a.created_at))[0];
    const fallbackScore: Record<number, number> = { 2: 61, 4: 44, 5: 82, 6: 55 };
    const runs = db.runs.filter((r) => r.project_id === p.id);
    return {
      id: p.id,
      title: p.title,
      course: p.course,
      owner: publicUser(p.owner_id),
      team_size: p.team_size,
      member_count: ids.size,
      status: p.status,
      health: p.health,
      start_date: p.start_date,
      deadline: p.deadline,
      progress_pct: progress(p.id) || ({ 4: 38, 5: 57, 6: 18 } as Record<number, number>)[p.id] || 0,
      next_milestone: nextMilestone(p.id),
      open_nudges: db.nudges.filter((n) => n.project_id === p.id && !n.read).length,
      pending_proposals: db.proposals.filter((x) => x.project_id === p.id && x.status === "draft").length,
      last_review: last ? { id: last.id, overall_score: last.overall_score, verdict: last.verdict, created_at: last.created_at } : null,
      last_review_score: last?.overall_score ?? fallbackScore[p.id] ?? null,
      runs_count: runs.length,
      runs_cost_usd: runs.reduce((s, r) => s + r.cost_usd, 0) || 0.35 * p.id,
      last_checkin_at: p.last_checkin_at,
    };
  });
});
route("GET", "/stats/usage", (): UsageStats => {
  if (currentUser().role !== "admin") fail(403, "Admin only");
  const agents = ["mentor", "scope", "datasets", "planner", "reviewer"];
  const by_day: UsageStats["by_day"] = [];
  for (let i = 13; i >= 0; i--) {
    for (const [j, agent] of agents.entries()) {
      const wave = Math.sin((i + j * 2) / 2.3) * 0.5 + 1;
      const base = [9000, 14000, 26000, 12000, 30000][j];
      const input = Math.round(base * wave * (i % 7 === 5 || i % 7 === 6 ? 0.4 : 1));
      const output = Math.round(input * 0.15);
      const rate = agent === "mentor" ? [3, 15] : [5, 25];
      by_day.push({ day: d(-i), agent, input_tokens: input, output_tokens: output, cost_usd: (input * rate[0] + output * rate[1]) / 1_000_000 });
    }
  }
  const by_agent = agents.map((agent) => {
    const rows = by_day.filter((r) => r.agent === agent);
    return {
      agent,
      runs: Math.round(rows.reduce((s, r) => s + r.input_tokens, 0) / 9000),
      input_tokens: rows.reduce((s, r) => s + r.input_tokens, 0),
      output_tokens: rows.reduce((s, r) => s + r.output_tokens, 0),
      cost_usd: rows.reduce((s, r) => s + r.cost_usd, 0),
    };
  });
  return { by_agent, by_day };
});

export async function mockRequest<T>(method: string, path: string, opts: RequestOptions): Promise<T> {
  await sleep(180 + Math.random() * 260, opts.signal);
  for (const [m, re, handler] of routes) {
    if (m !== method) continue;
    const match = path.match(re);
    if (match) return clone(handler(match, opts) ?? null) as T;
  }
  return fail(404, `Mock: no route for ${method} ${path}`);
}

/* ======================= streaming agent runs ======================= */

type Emit = AgentEvent;

function startRun(agent: string, projectId: number, trigger: string, task: string, parent: number | null = null): AgentRun {
  const cfg = db.agents.find((a) => a.key === agent);
  const r: AgentRun = {
    id: nextId(),
    project_id: projectId,
    agent,
    parent_run_id: parent,
    trigger,
    model: cfg?.model ?? "claude-opus-5-5",
    task,
    status: "running",
    final_text: "",
    input_tokens: 0,
    output_tokens: 0,
    cache_read_tokens: 0,
    cost_usd: 0,
    error: null,
    started_at: now(),
    finished_at: null,
  };
  db.runs.push(r);
  return r;
}

function record(run: AgentRun, type: AgentStep["type"], payload: Record<string, unknown>, tool: string | null = null, latency: number | null = null) {
  db.steps.push({ id: nextId(), run_id: run.id, idx: db.steps.filter((s) => s.run_id === run.id).length, type, tool, payload, latency_ms: latency, created_at: now() });
}

class Script {
  constructor(
    private signal: AbortSignal | undefined,
    private run: AgentRun,
  ) {}
  async *think(text: string): AsyncGenerator<Emit> {
    await sleep(500, this.signal);
    record(this.run, "thinking", { text });
    yield { type: "thinking", data: { text } };
  }
  async *tool(tool: string, input: Record<string, unknown>, summary: string, latency: number, ok = true, output: unknown = null): AsyncGenerator<Emit> {
    const step_id = nextId();
    await sleep(250, this.signal);
    record(this.run, "tool_call", { input, step_id }, tool);
    yield { type: "tool_call", data: { step_id, tool, input } };
    await sleep(Math.min(latency, 1400), this.signal);
    record(this.run, "tool_result", { ok, summary, output, step_id }, tool, latency);
    yield { type: "tool_result", data: { step_id, tool, ok, summary, output, latency_ms: latency } };
  }
  async *text(full: string): AsyncGenerator<Emit> {
    const parts = full.match(/\S+\s*/g) ?? [];
    for (let i = 0; i < parts.length; i += 3) {
      await sleep(35, this.signal);
      yield { type: "text", data: { delta: parts.slice(i, i + 3).join("") } };
    }
    record(this.run, "text", { text: full });
    this.run.final_text += full;
  }
  async *finish(tokens: [number, number]): AsyncGenerator<Emit> {
    const [inp, out] = tokens;
    const cost = (inp * 5 + out * 25) / 1_000_000;
    Object.assign(this.run, { input_tokens: inp, output_tokens: out, cache_read_tokens: Math.round(inp * 0.55), cost_usd: cost, status: "done", finished_at: now() });
    yield { type: "usage", data: { input_tokens: inp, output_tokens: out, cost_usd: cost } };
    yield { type: "run_finished", data: { run_id: this.run.id, status: "done", final_text: this.run.final_text } };
  }
}

async function* scopeAgent(projectId: number, task: string, trigger: string, parent: number | null, signal?: AbortSignal): AsyncGenerator<Emit> {
  const r = startRun("scope", projectId, trigger, task, parent);
  const s = new Script(signal, r);
  yield { type: "run_started", data: { run_id: r.id, agent: "scope", model: r.model } };
  yield* s.think("The idea is broad. I will narrow it to something a small team can finish, with measurable objectives, and check the literature for a realistic accuracy target.");
  yield* s.tool("get_project_state", {}, "Idea, team of 2, 12 h/week, 70 days left; scope v2 accepted", 40);
  yield* s.tool("search_papers", { query: "isolated sign language recognition keypoints benchmark", limit: 8 }, "Found 8 papers via OpenAlex (median 2021, top cited 1,240)", 960);
  yield* s.think("Pose-based models reach 85-90% on INCLUDE-50 for unseen signers. An 85% target is ambitious but defensible. I will tighten the latency metric and add a frozen benchmark split.");
  const base = latestScope(projectId) ?? (fx.scopeVersions[1] as ScopeFields);
  const proposal: Proposal = {
    id: nextId(),
    project_id: projectId,
    run_id: r.id,
    kind: "scope",
    title: "Sharper objectives with measurable targets and a risk matrix",
    status: "draft",
    decided_by: null,
    decided_at: null,
    created_at: now(),
    payload: {
      ...base,
      objectives: [...base.objectives.slice(0, 3), "Release a frozen, signer-independent benchmark split so results are reproducible"],
      success_metrics: [...base.success_metrics.slice(0, 2), "Benchmark split published in the repo by week 5"],
      feasibility_score: Math.min(95, (base.feasibility_score || 60) + 4),
      feasibility_notes: "Feasible within the remaining weeks. The frozen split costs about 6 hours and removes the main evaluation risk.",
    },
  };
  db.proposals.push(proposal);
  yield* s.tool("propose_scope", { title: proposal.title }, `Proposal #${proposal.id} created (waiting for approval)`, 30);
  record(r, "proposal", { proposal_id: proposal.id, kind: "scope", title: proposal.title });
  yield { type: "proposal", data: { proposal_id: proposal.id, kind: "scope", title: proposal.title } };
  yield* s.text(
    "I drafted a sharper scope:\n\n- **4 SMART objectives**, each with a number and a date\n- A **frozen benchmark split** so results are reproducible\n- Feasibility raised to **" +
      proposal.payload.feasibility_score +
      "/100**\n\nReview it and accept, edit or reject.",
  );
  yield* s.finish([18400, 3300]);
}

async function* datasetsAgent(projectId: number, task: string, trigger: string, parent: number | null, signal?: AbortSignal): AsyncGenerator<Emit> {
  const r = startRun("datasets", projectId, trigger, task, parent);
  const s = new Script(signal, r);
  yield { type: "run_started", data: { run_id: r.id, agent: "datasets", model: r.model } };
  yield* s.think("I will search Hugging Face and the literature, then verify every link before saving anything.");
  yield* s.tool("search_hf_datasets", { query: "indian sign language", limit: 10 }, "6 datasets found on the Hub", 820);
  yield* s.tool("get_hf_dataset_card", { repo_id: "Voxel51/WLASL" }, "WLASL: 21,083 videos, licence C-UDA, 2,000 glosses", 610);
  yield* s.tool("verify_url", { url: "https://zenodo.org/records/4010759" }, "200 OK (Zenodo, 0.4 s)", 410);
  yield* s.tool("verify_url", { url: "https://github.com/AI4Bharat/OpenHands" }, "200 OK (GitHub, 0.3 s)", 330);
  const ds: DatasetCandidate = {
    id: nextId(),
    project_id: projectId,
    source: "web",
    name: "OpenHands ISL pose dumps (INCLUDE keypoints)",
    url: "https://github.com/AI4Bharat/OpenHands",
    license: "Apache-2.0",
    size: "Pre-extracted pose for 4,287 videos",
    modality: "Pose keypoints",
    description: "Pre-computed MediaPipe keypoints for INCLUDE, saving about 20 GPU hours of extraction.",
    fit_score: 88,
    rationale: "Same keypoint format as our pipeline; lets the team skip video processing and train today.",
    link_ok: true,
    verified_at: now(),
    status: "suggested",
    created_at: now(),
  };
  db.datasets.push(ds);
  yield* s.tool("save_dataset_candidate", { name: ds.name, fit_score: ds.fit_score }, `Saved "${ds.name}" (fit 88)`, 22);
  yield* s.tool("search_arxiv", { query: "OpenHands sign language pose" }, "3 preprints found", 700);
  db.papers.push({
    id: nextId(),
    project_id: projectId,
    title: "OpenHands: Making Sign Language Recognition Accessible with Pose-based Pretrained Models",
    url: "https://arxiv.org/abs/2110.05877",
    year: 2022,
    venue: "ACL",
    authors: "Selvaraj, NC, Khapra, Kumar",
    cited_by: 74,
    summary: "Pose-based pretrained models across 6 sign languages including ISL.",
    relevance: "Gives a strong pretrained encoder and reported INCLUDE accuracy to compare against.",
    created_at: now(),
  });
  yield* s.tool("save_paper", { title: "OpenHands (ACL 2022)" }, "Saved paper (74 citations)", 18);
  yield* s.text("Found **1 new dataset** and **1 paper**. The OpenHands pose dumps match your keypoint pipeline exactly, so you can start training without extracting video.");
  yield* s.finish([41200, 5100]);
}

async function* plannerAgent(projectId: number, task: string, trigger: string, parent: number | null, signal?: AbortSignal): AsyncGenerator<Emit> {
  const r = startRun("planner", projectId, trigger, task, parent);
  const s = new Script(signal, r);
  const project = db.projects.find((p) => p.id === projectId)!;
  yield { type: "run_started", data: { run_id: r.id, agent: "planner", model: r.model } };
  yield* s.think("I will break the accepted scope into milestones with dependencies, then let the CPM scheduler fit them to the deadline.");
  yield* s.tool("get_project_state", {}, "Scope accepted; deadline " + project.deadline + "; 2 people x 12 h/week", 35);
  const existing = db.milestones.filter((m) => m.project_id === projectId);
  const template = existing.length ? existing : fx.milestones.filter((m) => m.project_id === 1);
  yield* s.tool("schedule_milestones", { milestones: template.length, deadline: project.deadline }, `Scheduled ${template.length} milestones; critical path ${template.filter((m) => m.on_critical_path).length} long; 6 days slack`, 120);
  const payload: PlanPayload = {
    summary: "Plan fits the deadline with 6 days of slack. Training and the web demo are on the critical path; ethics approval runs in parallel.",
    fits_deadline: true,
    critical_path: template.filter((m) => m.on_critical_path).map((m) => m.key),
    milestones: template.map((m) => ({
      key: m.key,
      title: m.title,
      description: m.description,
      deliverables: m.deliverables,
      depends_on: m.depends_on,
      effort_hours: m.effort_hours,
      start_date: m.start_date,
      due_date: m.due_date,
      on_critical_path: m.on_critical_path,
      slack_days: m.slack_days,
      checklist_item_ids: m.checklist_item_ids,
    })),
  };
  const proposal: Proposal = { id: nextId(), project_id: projectId, run_id: r.id, kind: "plan", title: "Milestone plan fitted to the deadline", status: "draft", decided_by: null, decided_at: null, created_at: now(), payload };
  db.proposals.push(proposal);
  yield* s.tool("propose_plan", { milestones: payload.milestones.length }, `Proposal #${proposal.id} created (waiting for approval)`, 28);
  record(r, "proposal", { proposal_id: proposal.id, kind: "plan", title: proposal.title });
  yield { type: "proposal", data: { proposal_id: proposal.id, kind: "plan", title: proposal.title } };
  yield* s.text(`I planned **${payload.milestones.length} milestones**. It fits the deadline with 6 days of slack. Accept the plan to replace your current milestones.`);
  yield* s.finish([17800, 3000]);
}

async function* reviewerAgent(projectId: number, sid: number, checklistId: number | undefined, signal?: AbortSignal): AsyncGenerator<Emit> {
  const sub = db.submissions.find((x) => x.id === sid);
  if (!sub) fail(404, "Submission not found");
  const cl = db.checklists.find((c) => c.id === (checklistId ?? db.projects.find((p) => p.id === projectId)?.checklist_id ?? 1)) ?? db.checklists[0];
  const r = startRun("reviewer", projectId, "review", `Review submission #${sid} against ${cl.name}`);
  const s = new Script(signal, r);
  yield { type: "run_started", data: { run_id: r.id, agent: "reviewer", model: r.model } };
  yield* s.tool("get_checklist", { checklist_id: cl.id }, `${cl.name}: ${cl.items.length} items, total weight ${cl.items.reduce((a, i) => a + i.weight, 0)}`, 40);
  if (sub.kind === "github") yield* s.tool("inspect_github_repo", { url: sub.url }, "41 files, 52 commits, last push today", 1700);
  else yield* s.tool("read_submission", { submission_id: sid }, `Read ${sub.kind === "pdf" ? "12 pages" : "pasted text"} (${sub.title})`, 300);
  yield* s.think("I will match each checklist item to quoted evidence and only mark an item met when the evidence is explicit.");
  const statuses: ReviewItem["status"][] = ["met", "met", "met", "partial", "met", "partial", "na", "partial", "missing"];
  const items: ReviewItem[] = [];
  for (const [i, item] of cl.items.entries()) {
    const status = statuses[i % statuses.length];
    const score = status === "met" ? 0.9 : status === "partial" ? 0.55 : 0;
    items.push({
      item_id: item.id,
      title: item.title,
      status,
      score,
      evidence: status === "missing" ? "No matching section found." : status === "na" ? "Not due at this stage." : `"${item.evidence}" present in the submission.`,
      feedback: status === "met" ? "Meets the requirement." : status === "partial" ? `Strengthen: ${item.description.toLowerCase()}` : status === "na" ? "Not assessed at this stage." : `Add: ${item.description.toLowerCase()}`,
    });
    if (i < 4) yield* s.tool("assess_item", { item_id: item.id, status, score }, `Recorded '${item.id}' as ${status} (${score})`, 9);
  }
  const weighted = items.filter((i) => i.status !== "na");
  const totalW = weighted.reduce((a, i) => a + (cl.items.find((c) => c.id === i.item_id)?.weight ?? 1), 0) || 1;
  const overall = Math.round((weighted.reduce((a, i) => a + i.score * (cl.items.find((c) => c.id === i.item_id)?.weight ?? 1), 0) / totalW) * 100);
  const review: Review = {
    id: nextId(),
    project_id: projectId,
    submission_id: sid,
    checklist_id: cl.id,
    run_id: r.id,
    items,
    overall_score: overall,
    verdict: overall >= 75 ? "On track" : overall >= 55 ? "Needs work" : "At risk",
    summary: "Solid progress since the last review. Evidence is clear for data and method; evaluation and ethics still need work before the final stage.",
    strengths: ["Clear, reproducible data pipeline", "Well-organised repository and README"],
    next_actions: ["Add an ablation study to the evaluation", "Write the Limitations and Ethics section", "Link milestone deliverables in the README"],
    schedule_status: "on_track",
    status: "done",
    created_at: now(),
  };
  db.reviews.push(review);
  yield* s.tool("finalize_review", { overall_score: overall }, `Review #${review.id} saved: ${overall}/100, ${review.verdict}`, 24, true, { review_id: review.id });
  yield* s.text(`Review complete: **${overall}/100 (${review.verdict})**. ${items.filter((i) => i.status === "met").length} of ${items.length} items met.`);
  db.nudges.push({ id: nextId(), project_id: projectId, kind: "review", health: "on_track", title: `Review scored ${overall} / 100`, body: "The Progress Reviewer finished your review.", data: { review_id: review.id }, read: false, created_at: now() });
  yield* s.finish([44000, 6900]);
}

async function* mentorChat(projectId: number, message: string, signal?: AbortSignal): AsyncGenerator<Emit> {
  db.chat.push({ id: nextId(), project_id: projectId, role: "user", content: message, agent: null, run_id: null, created_at: now() });
  const r = startRun("mentor", projectId, "chat", message);
  const s = new Script(signal, r);
  yield { type: "run_started", data: { run_id: r.id, agent: "mentor", model: r.model } };
  const lower = message.toLowerCase();
  const target = /scope|refine|objective|smart/.test(lower)
    ? "scope"
    : /dataset|data set|paper|literature/.test(lower)
      ? "datasets"
      : /plan|milestone|schedule|gantt|deadline/.test(lower)
        ? "planner"
        : null;
  yield* s.think(
    target
      ? `This needs the ${target === "scope" ? "Scope Refiner" : target === "datasets" ? "Dataset Scout" : "Milestone Planner"}. I'll check the project state, then delegate.`
      : "I can answer this directly from the project state.",
  );
  yield* s.tool("get_project_state", {}, "Scope v2 accepted · M3 in progress · latest review 76/100", 38);
  if (target) {
    const childTask = target === "scope" ? "Tighten the scope with measurable objectives" : target === "datasets" ? "Find more datasets and prior work" : "Re-plan the milestones to the deadline";
    const childGen = target === "scope" ? scopeAgent : target === "datasets" ? datasetsAgent : plannerAgent;
    let childId = 0;
    const gen = childGen(projectId, childTask, "delegate", r.id, signal);
    const first = await gen.next();
    if (!first.done && first.value.type === "run_started") childId = first.value.data.run_id;
    record(r, "delegate", { to_agent: target, task: childTask, child_run_id: childId });
    yield { type: "delegate", data: { to_agent: target, task: childTask, child_run_id: childId } };
    if (!first.done) yield first.value;
    yield* gen;
    yield* s.text(
      target === "datasets"
        ? "The **Dataset Scout** found a pose-keypoint version of INCLUDE that plugs straight into your pipeline. It's in the Datasets tab, ready to shortlist."
        : `The **${target === "scope" ? "Scope Refiner" : "Milestone Planner"}** drafted a proposal for you. Nothing changes until you accept it - use the buttons above or open the ${target === "scope" ? "Scope" : "Plan"} tab to compare side by side.`,
    );
  } else {
    yield* s.text(
      "Good question. Based on where you are:\n\n1. **This week** - finish GRU training (M3 is due in 8 days) and commit the confusion matrix.\n2. **In parallel** - submit the ethics form; the usability study depends on it.\n3. **Next** - start the web demo skeleton so inference latency is measured early.\n\n| Milestone | Due | Status |\n|---|---|---|\n| M3 Training | in 8 days | in progress |\n| M4 Ethics | in 14 days | in progress |\n| M5 Web demo | in 32 days | to do |\n\nWant me to ask the planner to re-check the schedule?",
    );
  }
  db.chat.push({ id: nextId(), project_id: projectId, role: "assistant", content: r.final_text, agent: "mentor", run_id: r.id, created_at: now() });
  yield* s.finish([9100, 1200]);
}

export async function* mockStream(path: string, body: unknown, signal?: AbortSignal): AsyncGenerator<AgentEvent> {
  await sleep(250, signal);
  let m: RegExpMatchArray | null;
  if ((m = path.match(/^\/projects\/(\d+)\/chat$/))) {
    const id = getProject(Number(m[1])).id;
    yield* mentorChat(id, (body as { message: string }).message, signal);
    return;
  }
  if ((m = path.match(/^\/projects\/(\d+)\/agents\/(\w+)\/run$/))) {
    const id = getProject(Number(m[1])).id;
    const task = (body as { task?: string }).task ?? "";
    const agent = m[2];
    const enabled = db.agents.find((a) => a.key === agent)?.enabled ?? true;
    if (!enabled) {
      yield { type: "error", data: { message: `The ${agent} agent is disabled by an admin.` } };
      return;
    }
    if (agent === "scope") yield* scopeAgent(id, task, "api", null, signal);
    else if (agent === "datasets") yield* datasetsAgent(id, task, "api", null, signal);
    else if (agent === "planner") yield* plannerAgent(id, task, "api", null, signal);
    else fail(404, `Unknown agent ${agent}`);
    return;
  }
  if ((m = path.match(/^\/projects\/(\d+)\/submissions\/(\d+)\/review$/))) {
    const id = getProject(Number(m[1])).id;
    yield* reviewerAgent(id, Number(m[2]), (body as { checklist_id?: number }).checklist_id, signal);
    return;
  }
  fail(404, `Mock: no stream for ${path}`);
}

