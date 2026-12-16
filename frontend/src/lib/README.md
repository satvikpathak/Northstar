# frontend/src/lib - client code shared by every page

- `api.ts` - the API client. `request()` adds `Authorization: Bearer <token>` (from `token.ts`) and turns any non-2xx answer into an `ApiError` with FastAPI's `detail` as the message. Every call is in the `api` object (`api.projects.list()`, `api.chat.send()`, ...).
  - 401 (except on `/auth/login`): `emitUnauthorized()` clears the token; `AuthProvider` (`auth.tsx`) clears the user and sends you to `/login?next=<page>`.
  - 429: reads `Retry-After` into `err.retryAfter` and adds "Try again in ..." to the message.
  - 503 `{code: "waking_up"}` from the edge while the free API host wakes: GETs only are retried, waiting `Retry-After` (5 s default, 10 s max) until `WAKE_GIVE_UP_MS` (90 s). Writes are never repeated.
  - `stream()` POSTs to an SSE endpoint with fetch (EventSource cannot POST) and yields agent events.
- `sse.ts` - `SSEParser` splits a `text/event-stream` body into events (handles CRLF split across chunks); `toAgentEvent` keeps only known types (`run_started`, `text`, `tool_call`, `tool_result`, `delegate`, `proposal`, `usage`, `run_finished`, `error`, ...); `readAgentEvents` reads a fetch Response.
- `token.ts` - token in localStorage under `pp_token`; `onUnauthorized` / `emitUnauthorized`.
- `auth.tsx` - `AuthProvider` and `useAuth()` (user, login, register, logout, `isStaff`); `homeFor(role)`, `safeNext()`.
- `queries.ts` - React Query keys (`qk`) and hooks `useProjects`, `useProject`, `useChecklists`.
- `use-agent-stream.ts` - `useAgentStream()` hook: runs a stream and keeps its status. `trace.ts` - `TraceBuilder` turns events or saved steps into a run tree.
- `agents.ts` - display data per agent (`AGENTS`: name, icon, colours) and `AGENT_ORDER`.
- `ml.ts` - `mlApi` and hooks for insights, ML scores, similar projects and `/evals/latest`. `prior.ts` - formula text for a checklist prior.
- `trained.ts` - `trainedApi` (`/ml/trained-models`, `/ml/research-area`, `/ml/task-types`), `useTrainedPrediction`.
- `limits.ts` - limits that must match the backend: `MAX_UPLOAD_MB`, `IDEA_MIN_CHARS`, `GITHUB_REPO_PATTERN`, `TRAINED_TOP_K`, `TRAINED_MAX_CHARS`.
- `config.ts` - `API_URL` / `API_BASE` (`NEXT_PUBLIC_API_URL`; same origin in production, `http://localhost:8000` in dev), `MOCK`, `MODELS`, `EFFORTS`, demo accounts.
- `mock/` - in-browser fake backend (`handler.ts`, `fixtures.ts`), used only when `NEXT_PUBLIC_MOCK=1`.
- `waking.ts` - "server is waking up" banner state. `edge-gate.ts`, `csp.ts` - origin lock and CSP for `src/middleware.ts`.
- Others: `types.ts` (API types), `public.ts`, `demo.ts`, `route-progress.ts`, `text.ts`, `utils.ts` (`cn`, dates). Tests: `__tests__/`.

To add an API call: add a method to the `api` object in `api.ts` and its types to `types.ts`.
