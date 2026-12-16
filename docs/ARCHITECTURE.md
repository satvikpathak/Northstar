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

A manual tool-use loop over the Messages API (`client.messages.stream`), chosen over hosted Managed Agents so
that every step can be traced in our own database, and so that side-effecting tools can wait for a human.

1. Build the request from the agent's config: system prompt (cached), tools (strict schemas), project context.
2. Stream the response. Thinking summaries, text deltas and tool calls are emitted as SSE events and stored as
   `agent_step` rows.
3. Run each tool call. Tools marked `requires_approval` (`propose_scope`, `propose_plan`) do not write final
   data: they create a **proposal** in `draft` state, which the student accepts, edits or rejects in the UI.
4. Loop until `end_turn`, a refusal, or the step limit. Tokens and cost are summed on the `agent_run` row.

### SSE event contract (`GET /api/runs/{run_id}/events`, also streamed from `POST /api/projects/{id}/chat`)

Each event is `event: <type>` + `data: <json>`.

| type | data |
|---|---|
| `run_started` | `{run_id, agent, model}` |
| `thinking` | `{text}` (summarised reasoning) |
| `text` | `{delta}` |
| `tool_call` | `{step_id, tool, input}` |
| `tool_result` | `{step_id, tool, ok, summary, output}` |
| `delegate` | `{to_agent, task, child_run_id}` |
| `proposal` | `{proposal_id, kind, title}` |
| `usage` | `{input_tokens, output_tokens, cost_usd}` |
| `run_finished` | `{run_id, status, final_text}` |
| `error` | `{message}` |

## Data model (`backend/app/models.py`)

`user` · `project` (+ `project_member`) · `scope_version` · `dataset_candidate` · `paper` · `milestone` ·
`checklist` (items as JSON) · `submission` · `review` (per-item results as JSON) · `proposal` ·
`agent_config` · `agent_run` · `agent_step` · `chat_message` · `nudge`.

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
