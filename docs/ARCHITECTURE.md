# ProjectPilot - Architecture

ProjectPilot is an autonomous, multi-agent mentor for student projects. It helps a team refine its project
scope, find datasets and prior work, plan milestones, and review submitted progress against a checklist that
the faculty can customise.

```
            Next.js frontend (App Router, Tailwind)
   Dashboard · Project workspace · Faculty view · Admin · Evals
                         │  REST + Server-Sent Events
                         ▼
                 FastAPI backend (Python 3.12)
   ┌──────────────┬─────────────────────┬──────────────────────┐
   │ REST routers │  Agent runtime       │ Autonomous scheduler │
   │ auth, CRUD   │  (tool loop, trace,  │ (APScheduler: weekly │
   │ approvals    │   approvals, SSE)    │  check-ins, nudges)  │
   └──────┬───────┴─────────┬───────────┴──────────┬───────────┘
          │                 │ tools                │
          ▼                 ▼                      ▼
   Postgres / SQLite   Hugging Face Hub · OpenAlex · arXiv · GitHub REST
   (SQLModel)          PDF extraction · CPM scheduler · ICS export
                         │
                         ▼
                 Claude API (Anthropic SDK)
```

## Agents

Every agent is a row in `agent_config` (seeded from `backend/app/seeds/agents.yaml`). Its system prompt, model,
effort, tool list and step limit can be edited live from the Admin page; the next run uses the new values.

| Agent | Key | Job | Tools |
|---|---|---|---|
| Mentor (orchestrator) | `mentor` | Chat entry point. Answers directly or delegates to a specialist. | `get_project_state`, `delegate` |
| Scope Refiner | `scope` | Turns a rough idea into a SMART problem statement, objectives, in/out of scope, deliverables, feasibility and risks. | `get_project_state`, `search_papers`, `propose_scope` |
| Dataset Scout | `datasets` | Finds real datasets and prior work, verifies every link, ranks by fit, records licence and size. | `search_hf_datasets`, `get_hf_dataset_card`, `search_papers`, `search_arxiv`, `verify_url`, `save_dataset_candidate`, `save_paper` |
| Milestone Planner | `planner` | Builds a work-breakdown with dependencies and effort, then the deterministic scheduler fits it to the deadline and finds the critical path. | `get_project_state`, `schedule_milestones`, `propose_plan` |
| Progress Reviewer | `reviewer` | Reads a submission (PDF, GitHub repo, text), assesses every checklist item with quoted evidence, scores it and compares progress with the plan. | `get_checklist`, `read_submission`, `inspect_github_repo`, `assess_item`, `finalize_review` |

### Runtime (`backend/app/agents/runtime.py`)

A manual tool-use loop over the Messages API, chosen over hosted Managed Agents so that every step can be
traced in our own database, and so that side-effecting tools can wait for a human. Every model call opens its
stream through `llm.message_stream`: Opus 5.5 and Sonnet 5.5 requests go through `client.beta.messages.stream`
with server-side refusal fallbacks (`betas=["server-side-fallback-2026-07-01"]`, `fallbacks="default"`), so a
request the safety classifiers decline is re-run on the recommended fallback model in the same call; Haiku 5.5
has no server-side fallback and uses `client.messages.stream`. If the API rejects the fallback parameter with
a definite first-attempt 400, the request is sent once more without it and a warning is logged. The client
is built with SDK retries off (`max_retries=0`) so each call is billed for at most the attempts the spend
ledger reserved.

1. Build the request from the agent's config: system prompt and tools (strict schemas) with a cache breakpoint, plus
   top-level automatic caching so each turn of the tool loop reads the earlier turns from the cache; project context.
2. Stream the response. Thinking summaries, text deltas and tool calls are emitted as SSE events and stored as
   `agent_step` rows.
3. Run each tool call. Tools marked `requires_approval` (`propose_scope`, `propose_plan`) do not write final
   data: they create a **proposal** in `draft` state, which the student accepts, edits or rejects in the UI.
4. Loop until `end_turn`, a refusal, or the step limit. Tokens and cost are summed on the `agent_run` row
   (after a fallback, each attempt at its own model's price, from `usage.iterations`).
5. A `fallback` content block marks where one model handed over to the next. It is sent back in the history
   exactly where it appeared and never shown as text; the declining model's thinking and tool calls before it
   are dropped and not run. Each hand-over is stored as a `fallback` step.

At startup, runs and reviews still marked `running` (a restart cut them off) are marked `failed` with the
error "Interrupted by a server restart". This assumes one API process; several replicas would need a
heartbeat instead.

### SSE event contract (`GET /api/runs/{run_id}/events`, also streamed from `POST /api/projects/{id}/chat`)

Each event is `event: <type>` + `data: <json>`. Every `data` also carries `agent` and `run_id`, so a delegated
specialist's events can be told apart from the mentor's in the same stream.

| type | data |
|---|---|
| `run_started` | `{run_id, agent, model, parent_run_id}` (+ `review_id` on a review stream) |
| `thinking` | `{text}` (summarised reasoning) |
| `text` | `{delta}` |
| `tool_call` | `{step_id, tool, input}` |
| `tool_result` | `{step_id, tool, ok, summary, output}` |
| `delegate` | `{to_agent, task, child_run_id}` |
| `proposal` | `{proposal_id, kind, title}` |
| `usage` | `{input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, cost_usd}` (run totals so far; `input_tokens` counts only uncached input) |
| `fallback` | `{from_model, to_model, category, sticky}` (a refusal moved the turn to a fallback model; `sticky` when the API routed it there directly because an earlier turn fell back) |
| `run_finished` | `{run_id, status, final_text, error}` |
| `error` | `{message}` |

## Data model (`backend/app/models.py`)

`user` · `project` (+ `project_member`) · `scope_version` · `dataset_candidate` · `paper` · `milestone` ·
`checklist` (items as JSON) · `submission` · `review` (per-item results as JSON) · `proposal` ·
`agent_config` · `agent_run` · `agent_step` · `chat_message` · `nudge` · `model_call_ledger` (content-free spend
accounting that the cost caps read; kept when a project is deleted, see API.md).

## Autonomy

`services/scheduler.py` runs a check-in for every active project on a schedule (and on demand from the UI):
it reads new GitHub commits since the last check, compares them with upcoming milestones, flags risk
(`on_track` / `at_risk` / `behind`) and writes a `nudge` the team sees on its dashboard.

## Customisation points (what can be changed live in a demo)

- Agent prompts, model, effort, tools and step limit: Admin -> Agents.
- Checklists and rubrics (items, weights, stages, evidence rules): Admin -> Checklists, or YAML in
  `backend/app/seeds/checklists/`.
- Semester calendar and weekly hours used by the scheduler: project settings.
- Check-in frequency: `CHECKIN_CRON` env var.
- Cost and abuse caps: `MAX_DAILY_COST_USD_GLOBAL`, `MAX_DAILY_COST_USD_PER_PROJECT`,
  `MAX_RUNS_PER_HOUR_PER_USER` env vars.
