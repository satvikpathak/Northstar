/** REST client for the backend: request() with auth, wake-up retries and errors, stream() for SSE, and api.*. */

import { READ_ONLY_MESSAGE, demoMaySend, readOnlySession } from "./read-only";
import { API_BASE, MOCK } from "./config";
import { emitUnauthorized, getToken } from "./token";
import { readAgentEvents } from "./sse";
import { markRetrying, trackRequest } from "./waking";
import type {
  AgentConfig,
  AgentConfigUpdate,
  AgentEvent,
  AgentRun,
  AuthResponse,
  ChatMessage,
  Checklist,
  ChecklistInput,
  DatasetCandidate,
  DatasetStatus,
  FacultyProjectRow,
  Milestone,
  Nudge,
  Paper,
  Project,
  ProjectDetail,
  ProjectInput,
  ProjectSummary,
  Proposal,
  ProposalStatus,
  RegisterInput,
  Review,
  RunDetail,
  RunsResponse,
  ScopeFields,
  ScopeVersion,
  Submission,
  SubmissionInput,
  ToolInfo,
  UsageStats,
  User,
  AiKeyStatus,
  AiProvider,
} from "./types";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public body?: unknown,
    /** Seconds from the `Retry-After` header (429 from the agent cost and abuse guard). */
    public retryAfter?: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** "45 seconds", "12 minutes", "3 hours". */
export function formatRetryAfter(seconds: number): string {
  if (seconds < 90) return `${Math.max(1, Math.round(seconds))} seconds`;
  if (seconds < 90 * 60) return `${Math.round(seconds / 60)} minutes`;
  return `${Math.round(seconds / 3600)} hours`;
}

type Method = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

export interface RequestOptions {
  body?: unknown;
  form?: FormData;
  query?: Record<string, string | number | boolean | undefined | null>;
  signal?: AbortSignal;
  accept?: string;
}

function buildUrl(path: string, query?: RequestOptions["query"]): string {
  const url = `${API_BASE}${path}`;
  if (!query) return url;
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== null) qs.set(k, String(v));
  const s = qs.toString();
  return s ? `${url}?${s}` : url;
}

function headers(opts: RequestOptions, token: string | null): HeadersInit {
  const h: Record<string, string> = { Accept: opts.accept ?? "application/json" };
  if (token) h.Authorization = `Bearer ${token}`;
  if (opts.body !== undefined && !opts.form) h["Content-Type"] = "application/json";
  return h;
}

/** FastAPI returns `{detail: string}` or, for 422, `{detail: [{msg, loc}]}`. */
function errorMessage(status: number, body: unknown): string {
  if (body && typeof body === "object" && "detail" in body) {
    const d = (body as { detail: unknown }).detail;
    if (typeof d === "string") return d;
    if (Array.isArray(d))
      return d
        .map((e) => {
          if (e && typeof e === "object" && "msg" in e) {
            const loc = Array.isArray((e as { loc?: unknown[] }).loc)
              ? (e as { loc: unknown[] }).loc.filter((p) => p !== "body").join(".")
              : "";
            return loc ? `${loc}: ${(e as { msg: string }).msg}` : (e as { msg: string }).msg;
          }
          return String(e);
        })
        .join("; ");
  }
  if (status === 0) return "Cannot reach the Northstar API. Is the backend running?";
  return `Request failed (${status})`;
}

/** How long a GET keeps retrying while the API wakes up (src/lib/waking.ts), and the longest single wait. */
export const WAKE_GIVE_UP_MS = 90_000;
const WAKE_MAX_WAIT_MS = 10_000;
const WAKE_DEFAULT_WAIT_MS = 5_000;

/** The wait before retrying a waking_up answer: its Retry-After (seconds), capped; 5 s when missing or invalid. */
export function wakeDelayMs(retryAfter: string | null): number {
  const seconds = Number(retryAfter);
  if (!retryAfter || !Number.isFinite(seconds) || seconds <= 0) return WAKE_DEFAULT_WAIT_MS;
  return Math.min(seconds * 1000, WAKE_MAX_WAIT_MS);
}

/** The edge answers 503 {code: "waking_up"} while the sleeping API starts; any other 503 is a real error. */
async function isWakingUp(res: Response): Promise<boolean> {
  if (res.status !== 503) return false;
  try {
    const body: unknown = await res.clone().json();
    return !!body && typeof body === "object" && (body as { code?: unknown }).code === "waking_up";
  } catch {
    return false;
  }
}

function wait(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(new DOMException("Aborted", "AbortError"));
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      clearTimeout(timer);
      reject(new DOMException("Aborted", "AbortError"));
    };
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

async function send(method: Method, path: string, opts: RequestOptions = {}): Promise<Response> {
  let res: Response;
  let usedToken: string | null = null; // the token the answer below was sent with
  const started = Date.now();
  // Shows the "waking up" banner if the answer takes long (for a stream: until its first bytes arrive).
  const done = trackRequest();
  try {
    for (;;) {
      try {
        usedToken = getToken();
        res = await fetch(buildUrl(path, opts.query), {
          method,
          headers: headers(opts, usedToken),
          body: opts.form ?? (opts.body !== undefined ? JSON.stringify(opts.body) : undefined),
          signal: opts.signal,
        });
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") throw err;
        throw new ApiError(0, errorMessage(0, null));
      }
      // Only reads are retried: repeating a write could apply it twice. A write gets the friendly message below.
      if (method !== "GET" || !(await isWakingUp(res))) break;
      const delay = wakeDelayMs(res.headers.get("Retry-After"));
      if (Date.now() - started + delay > WAKE_GIVE_UP_MS) break;
      const stop = markRetrying();
      try {
        await wait(delay, opts.signal);
      } finally {
        stop();
      }
    }
  } finally {
    done();
  }
  if (!res.ok) {
    let body: unknown = null;
    try {
      body = await res.json();
    } catch {
      /* non-JSON error */
    }
    if (res.status === 401 && !path.startsWith("/auth/login")) emitUnauthorized(usedToken);
    let message = errorMessage(res.status, body);
    let retryAfter: number | undefined;
    if (res.status === 429) {
      const header = Number(res.headers.get("Retry-After"));
      retryAfter = Number.isFinite(header) && header > 0 ? header : undefined;
      // The server message may already say when to retry; add the wait only when it does not.
      if (retryAfter && !/try again/i.test(message)) message = `${message.replace(/\.?\s*$/, ".")} Try again in ${formatRetryAfter(retryAfter)}.`;
    }
    throw new ApiError(res.status, message, body, retryAfter);
  }
  return res;
}

export async function request<T>(method: Method, path: string, opts: RequestOptions = {}): Promise<T> {
  if (MOCK) {
    const { mockRequest } = await import("./mock/handler");
    const usedToken = getToken();
    try {
      return await mockRequest<T>(method, path, opts);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401 && !path.startsWith("/auth/login")) emitUnauthorized(usedToken);
      throw err;
    }
  }
  if (readOnlySession() && !demoMaySend(method, path)) {
    // The server would refuse it (403): say so without sending it. Write controls are disabled anyway.
    throw new ApiError(403, READ_ONLY_MESSAGE);
  }
  const res = await send(method, path, opts);
  if (res.status === 204) return undefined as T;
  const type = res.headers.get("content-type") ?? "";
  if (type.includes("application/json")) return (await res.json()) as T;
  return (await res.text()) as T;
}

/**
 * POST to a streaming endpoint and yield parsed agent events.
 * EventSource cannot POST or send headers, so this uses fetch + ReadableStream.
 */
export async function* stream(path: string, body: unknown, signal?: AbortSignal): AsyncGenerator<AgentEvent> {
  if (MOCK) {
    const { mockStream } = await import("./mock/handler");
    yield* mockStream(path, body, signal);
    return;
  }
  const res = await send("POST", path, { body, signal, accept: "text/event-stream" });
  yield* readAgentEvents(res, signal);
}

/**
 * `GET /projects/{id}/runs` returns a bare list (docs/API.md "runs with totals": each run carries
 * `total_cost_usd`/`total_tokens` for itself plus its children). Tolerate `{runs, totals}` too.
 * With `include_children=true` every run is in the list, so summing each run's own cost counts nothing twice.
 */
function normaliseRuns(data: AgentRun[] | RunsResponse): RunsResponse {
  const runs = Array.isArray(data) ? data : (data.runs ?? []);
  const totals =
    !Array.isArray(data) && data.totals
      ? data.totals
      : {
          runs: runs.length,
          input_tokens: runs.reduce((s, r) => s + (r.input_tokens ?? 0), 0),
          output_tokens: runs.reduce((s, r) => s + (r.output_tokens ?? 0), 0),
          cost_usd: runs.reduce((s, r) => s + (r.cost_usd ?? 0), 0),
        };
  return { runs, totals };
}

function submissionForm(input: SubmissionInput): FormData {
  const form = new FormData();
  form.set("kind", input.kind);
  if (input.title) form.set("title", input.title);
  if (input.stage) form.set("stage", input.stage);
  if (input.milestone_id != null) form.set("milestone_id", String(input.milestone_id));
  if (input.file) form.set("file", input.file);
  if (input.url) form.set("url", input.url);
  if (input.text) form.set("text", input.text);
  return form;
}

const p = (id: number | string) => `/projects/${id}`;

export const api = {
  // Bounded, so a hanging API cannot hold back UI that waits for the demo flag.
  health: () =>
    request<{ status: string; demo?: boolean; llm_fake?: boolean }>("GET", "/health", { signal: AbortSignal.timeout(4000) }),
  /** Public landing facts, counted by the server (no sign-in). */
  publicStats: () => request<PublicStats>("GET", "/public/stats", { signal: AbortSignal.timeout(6000) }),
  publicAgents: () => request<PublicAgents>("GET", "/public/agents", { signal: AbortSignal.timeout(6000) }),
  auth: {
    login: (email: string, password: string) => request<AuthResponse>("POST", "/auth/login", { body: { email, password } }),
    register: (input: RegisterInput) => request<AuthResponse>("POST", "/auth/register", { body: input }),
    me: () => request<User>("GET", "/auth/me"),
  },
  /** One click into the public read-only demo: a session for the demo student or faculty, no password. */
  demo: {
    session: (role: "student" | "faculty") => request<AuthResponse>("POST", "/demo/session", { body: { role } }),
  },
  /** Your own data (GDPR): everything about you as JSON, and account deletion (password required). */
  account: {
    exportData: () => request<unknown>("GET", "/account/export"),
    remove: (password: string) => request<void>("DELETE", "/account", { body: { password } }),
    /** Your own model API key: never returned, only its provider, model and last 4 characters. */
    aiKey: () => request<AiKeyStatus>("GET", "/account/ai-key"),
    aiProviders: () => request<AiProvider[]>("GET", "/account/ai-providers"),
    saveAiKey: (body: { provider: AiProvider["id"]; api_key: string; model?: string }) => request<AiKeyStatus>("PUT", "/account/ai-key", { body }),
    setAiModel: (model: string) => request<AiKeyStatus>("PATCH", "/account/ai-key", { body: { model } }),
    deleteAiKey: () => request<void>("DELETE", "/account/ai-key"),
  },
  projects: {
    list: () => request<ProjectSummary[]>("GET", "/projects"),
    create: (input: ProjectInput) => request<Project>("POST", "/projects", { body: input }),
    get: (id: number | string) => request<ProjectDetail>("GET", p(id)),
    update: (id: number | string, patch: Partial<ProjectInput>) => request<Project>("PATCH", p(id), { body: patch }),
    remove: (id: number | string) => request<void>("DELETE", p(id)),
    /** A copy you own: fields, current scope, milestones, datasets and papers (not members, chat, runs or reviews). */
    duplicate: (id: number | string) => request<Project>("POST", `${p(id)}/duplicate`),
    addMember: (id: number | string, email: string) => request<unknown>("POST", `${p(id)}/members`, { body: { email } }),
  },
  scope: {
    list: (id: number | string) => request<ScopeVersion[]>("GET", `${p(id)}/scope`),
    create: (id: number | string, fields: ScopeFields) => request<ScopeVersion>("POST", `${p(id)}/scope`, { body: fields }),
    accept: (id: number | string, versionId: number) =>
      request<ScopeVersion>("POST", `${p(id)}/scope/${versionId}/accept`),
  },
  datasets: {
    list: (id: number | string) => request<DatasetCandidate[]>("GET", `${p(id)}/datasets`),
    setStatus: (id: number | string, did: number, status: DatasetStatus) =>
      request<DatasetCandidate>("PATCH", `${p(id)}/datasets/${did}`, { body: { status } }),
    remove: (id: number | string, did: number) => request<void>("DELETE", `${p(id)}/datasets/${did}`),
  },
  papers: {
    list: (id: number | string) => request<Paper[]>("GET", `${p(id)}/papers`),
    remove: (id: number | string, pid: number) => request<void>("DELETE", `${p(id)}/papers/${pid}`),
  },
  milestones: {
    list: (id: number | string) => request<Milestone[]>("GET", `${p(id)}/milestones`),
    update: (id: number | string, mid: number, patch: Partial<Milestone>) =>
      request<Milestone>("PATCH", `${p(id)}/milestones/${mid}`, { body: patch }),
    ics: (id: number | string) => request<string>("GET", `${p(id)}/plan.ics`, { accept: "text/calendar" }),
  },
  proposals: {
    list: (id: number | string, status?: ProposalStatus) =>
      request<Proposal[]>("GET", `${p(id)}/proposals`, { query: { status } }),
    accept: (id: number | string, pid: number, payload?: unknown) =>
      request<unknown>("POST", `${p(id)}/proposals/${pid}/accept`, {
        body: payload === undefined ? undefined : { payload },
      }),
    reject: (id: number | string, pid: number) => request<Proposal>("POST", `${p(id)}/proposals/${pid}/reject`),
  },
  checklists: {
    list: () => request<Checklist[]>("GET", "/checklists"),
    get: (cid: number) => request<Checklist>("GET", `/checklists/${cid}`),
    create: (input: ChecklistInput) => request<Checklist>("POST", "/checklists", { body: input }),
    update: (cid: number, input: ChecklistInput) => request<Checklist>("PUT", `/checklists/${cid}`, { body: input }),
    remove: (cid: number) => request<void>("DELETE", `/checklists/${cid}`),
  },
  submissions: {
    create: (id: number | string, input: SubmissionInput) =>
      request<Submission>("POST", `${p(id)}/submissions`, { form: submissionForm(input) }),
    list: (id: number | string) => request<Submission[]>("GET", `${p(id)}/submissions`),
  },
  reviews: {
    list: (id: number | string) => request<Review[]>("GET", `${p(id)}/reviews`),
    get: (rid: number | string) => request<Review>("GET", `/reviews/${rid}`),
  },
  chat: {
    history: (id: number | string) => request<ChatMessage[]>("GET", `${p(id)}/chat`),
    send: (id: number | string, message: string, signal?: AbortSignal) =>
      stream(`${p(id)}/chat`, { message, agent: "mentor" }, signal),
  },
  agents: {
    run: (id: number | string, agent: "scope" | "datasets" | "planner", task: string, signal?: AbortSignal) =>
      stream(`${p(id)}/agents/${agent}/run`, { task }, signal),
    review: (id: number | string, sid: number, checklistId?: number | null, signal?: AbortSignal) =>
      stream(`${p(id)}/submissions/${sid}/review`, checklistId ? { checklist_id: checklistId } : {}, signal),
    checkin: (id: number | string) => request<Nudge>("POST", `${p(id)}/checkin`),
  },
  runs: {
    /** Top-level runs and their delegated children (the Activity page nests them by parent_run_id). */
    list: async (id: number | string) =>
      normaliseRuns(await request<AgentRun[] | RunsResponse>("GET", `${p(id)}/runs`, { query: { include_children: true, limit: 500 } })),
    get: (runId: number | string) => request<RunDetail>("GET", `/runs/${runId}`),
  },
  nudges: {
    list: (id: number | string) => request<Nudge[]>("GET", `${p(id)}/nudges`),
    markRead: (id: number | string, nid: number, read = true) =>
      request<Nudge>("PATCH", `${p(id)}/nudges/${nid}`, { body: { read } }),
  },
  admin: {
    agents: () => request<AgentConfig[]>("GET", "/admin/agents"),
    updateAgent: (key: string, patch: AgentConfigUpdate) =>
      request<AgentConfig>("PUT", `/admin/agents/${key}`, { body: patch }),
    resetAgent: (key: string) => request<AgentConfig>("POST", `/admin/agents/${key}/reset`),
    tools: () => request<ToolInfo[]>("GET", "/admin/tools"),
  },
  faculty: {
    overview: () => request<FacultyProjectRow[]>("GET", "/faculty/overview"),
  },
  stats: {
    usage: () => request<UsageStats>("GET", "/stats/usage"),
  },
};

export function isApiError(err: unknown, status?: number): err is ApiError {
  return err instanceof ApiError && (status === undefined || err.status === status);
}

/** GET /api/public/stats: numbers for the landing page, counted by the server. `tests` is null when the build has
 *  no generated test count. */
export interface PublicStats {
  tests: number | null;
  tests_counted_at: string | null;
  tools: number;
  approval_tools: number;
  checklist_items: number;
  checklists: number;
  runs_per_hour: number;
}

/** GET /api/public/agents: the enabled agents, in order (Mentor first). `example` is a sentence about a recent
 *  real run, or null. */
export interface PublicAgent {
  key: string;
  name: string;
  tagline: string;
  does: string;
  approval: boolean;
  example: string | null;
}
export interface PublicAgents {
  count: number;
  agents: PublicAgent[];
}
