# Northstar - REST API contract

Base path `/api`. JSON everywhere. Auth: `Authorization: Bearer <jwt>` (from `/api/auth/login` or `/register`).
Errors: `{"detail": "..."}` with 400/401/403/404/409/413/415/422/429 (422 from body validation carries FastAPI's list of errors; 429 is the agent cost and abuse guard below). Dates are ISO `YYYY-MM-DD`, timestamps ISO 8601 UTC.
A user sees a project if they own it, are a member, or are faculty/admin; otherwise 404.

## Auth  (lane A)
| Method | Path | Body | Returns |
|---|---|---|---|
| POST | /auth/register | `{email, name, password, role?, invite_code?}` (role student by default; faculty needs `invite_code` = `FACULTY_INVITE_CODE`; admin cannot self-register: 403) | 201 `{token, user}` |
| POST | /auth/login | `{email, password}` | `{token, user}` |
| GET | /auth/me | - | `user` (`{id, email, name, role}`) |

## Projects  (lane A)
| GET | /projects | - | list of project summaries `{id,owner_id,title,course,status,health,start_date,deadline,progress_pct,next_milestone{id,key,title,due_date,status},open_nudges}`, ordered by deadline |
| POST | /projects | `{title, idea, course?, domain?, team_size?, weekly_hours?, start_date, deadline, github_url?, checklist_id?}` (checklist defaults to the default checklist) | 201 project |
| GET | /projects/{id} | - | full project + `progress_pct`, `next_milestone`, `owner`, `members`, `checklist{id,slug,name}`, `scope` (latest accepted or latest), `milestones`, `datasets`, `papers`, `latest_review` (newest finished review, else the newest of any status), `nudges` (latest 20), `pending_proposals` |
| PATCH | /projects/{id} | any editable field | project |
| POST | /projects/{id}/duplicate | - (anyone who can see the project) | 201 project owned by the caller: title + " (copy)" (cut to fit 200 chars), the same fields with `health` unknown and no check-in, the current scope as version 1, all milestones, datasets and papers, in one transaction. Members, chat, agent runs, reviews, submissions, uploads, nudges, proposals and ML rows are not copied |
| DELETE | /projects/{id} | - (owner or admin) | 204, erases everything under the project in one transaction: agent runs (with every delegated child run, at any depth) and their steps, chat messages, nudges, proposals, reviews, submissions and their uploaded files, milestones, datasets, papers, scope versions and members. Rows of other projects that pointed at a deleted run keep their content and lose the link (`run_id` null). The content-free spend ledger is kept, so deleting a project does not reset the daily caps |
| POST | /projects/{id}/members | `{email}` (owner or staff; user must exist) | 201 user |
| DELETE | /projects/{id}/members/{user_id} | - (owner/staff, or yourself to leave) | 204 |

## Scope  (lane A)
| GET | /projects/{id}/scope | - | list of scope versions (newest first) |
| POST | /projects/{id}/scope | scope fields (user edit) | 201 new version, `created_by="user"`, accepted |
| POST | /projects/{id}/scope/{version_id}/accept | - | version |

## Datasets and papers  (lane A)
| GET | /projects/{id}/datasets | `?status=` | list, best fit first |
| PATCH | /projects/{id}/datasets/{did} | `{status}` (suggested/shortlisted/rejected) | dataset |
| DELETE | /projects/{id}/datasets/{did} | - | 204 |
| GET | /projects/{id}/papers | - | list |
| DELETE | /projects/{id}/papers/{pid} | - | 204 |

## Plan  (lane A; scheduling maths in lane B `app/services/scheduler_cpm.py`)
| GET | /projects/{id}/milestones | - | list ordered by start_date |
| PATCH | /projects/{id}/milestones/{mid} | `{status?, title?, due_date?, ...}` | milestone (`done` sets completed_at) |
| GET | /projects/{id}/plan.ics | - | `text/calendar` with one VEVENT per milestone |

## Proposals (human approval of agent output)  (lane A)
| GET | /projects/{id}/proposals | `?status=draft` | list |
| POST | /projects/{id}/proposals/{pid}/accept | optional `{payload}` (edited) | `{proposal, scope}` or `{proposal, milestones}`; 409 if not draft, 422 if invalid |
| POST | /projects/{id}/proposals/{pid}/reject | - | proposal |

Payloads (written by lane B tools, applied by lane A `app/services/proposals.py: apply_proposal`):
- `kind="scope"`: `{problem_statement, objectives[], in_scope[], out_of_scope[], deliverables[], success_metrics[], risks[{risk,likelihood,impact,mitigation}], feasibility_score, feasibility_notes}` -> new accepted ScopeVersion, project.status=scoped.
- `kind="plan"`: `{summary, fits_deadline, critical_path[keys], milestones[{key,title,description,deliverables[],depends_on[],effort_hours,start_date,due_date,on_critical_path,slack_days,checklist_item_ids[]}]}` -> replaces the project milestones, project.status=planned.

## Checklists  (lane A)
| GET | /checklists | - | list |
| GET | /checklists/{id} | - | checklist |
| POST | /checklists | `{slug,name,description,items[],is_default?}` (faculty/admin) | 201 checklist |
| PUT | /checklists/{id} | same (faculty/admin) | checklist |
| DELETE | /checklists/{id} | (admin) | 204 |
Item: `{id, title, description, stage: proposal|midterm|final|any, weight: number, evidence: string}`.

## Submissions and reviews  (lane A stores; lane B runs the reviewer)
| POST | /projects/{id}/submissions | multipart: `kind` (pdf/github/text/url), `title?`, `stage?`, `milestone_id?`, `file?`, `url?`, `text?` | 201 submission with `text` (PDF text extracted with pypdf); 413 too large, 415 not a PDF; a form field over 1 MB is rejected with 400 by the multipart parser |
| GET | /projects/{id}/submissions | - | list (newest first, `text_preview` instead of `text`) |
| GET | /projects/{id}/submissions/{sid} | - | submission with full `text` |
| GET | /projects/{id}/reviews | `?submission_id=` | list (newest first) |
| GET | /reviews/{rid} | - | review |

## Agents and runs  (lane B)
| POST | /projects/{id}/chat | `{message, agent?: "mentor"}` | `text/event-stream` (see ARCHITECTURE.md SSE contract) |
| GET | /projects/{id}/chat | - | chat history `[{id, role, content, agent, run_id, synthetic, created_at}]`; `synthetic` marks a notice the server wrote when a run ended without an answer (shown to the team, never sent back to the model; notices written before the field existed are marked at every start) |
| POST | /projects/{id}/agents/{agent}/run | `{task}` (scope/datasets/planner) | `text/event-stream` |
| POST | /projects/{id}/submissions/{sid}/review | `{checklist_id?}` | `text/event-stream` (reviewer) |
| POST | /projects/{id}/checkin | - | nudge (runs the autonomous check-in now; the cost guard applies only when a model key is configured) |
| GET | /projects/{id}/runs | - | runs with totals |
| GET | /runs/{run_id} | - | run + steps (trace) |

### Cost and abuse guard (429)

Before any agent run starts (chat, `/agents/{agent}/run`, a review, and a check-in that uses the model), the
server checks three caps and answers `429 {"detail": "..."}` with a `Retry-After` header (seconds) instead of
opening the stream:

- the model spend today across every project and user (the daily budget of the one API key), against
  `MAX_DAILY_COST_USD_GLOBAL` (default 3.0);
- the project's model spend today, against `MAX_DAILY_COST_USD_PER_PROJECT` (default 5.0);
- the user's agent runs started in the last hour (top-level runs; delegated child runs do not count), against
  `MAX_RUNS_PER_HOUR_PER_USER` (default 30). The route checks this limit and counts the new run in one
  locked step (`spend_ledger.claim_run_slot`), so two requests at the limit cannot both start.

A value of 0 or less turns a cap off. All three read the spend ledger (`model_call_ledger`), not `agent_run`:

- Every model call (agent turns and the check-in nudge) first reserves an upper bound on its cost. Input:
  the free `count_tokens` result plus 10% and 2,000 tokens when that endpoint answers (cached per request
  shape), otherwise one token per character of the JSON-encoded request; either way at the cache-write
  price. Output: `max_tokens` (`AGENT_MAX_TOKENS`, default 16,000, for the agents). Opus 5.5 and Sonnet 5.5
  requests carry server-side refusal fallbacks, so they also reserve a second attempt at the dearest
  fallback price: at least 16,000 x ($20 + $25)/M = $0.72 per Opus 5.5 call before input. The check and the
  reservation run in one short transaction
  under a lock (a process lock, plus `pg_advisory_xact_lock` on Postgres or `BEGIN IMMEDIATE` on a SQLite
  file), so concurrent runs are admitted one call at a time and never pass a cap together. A call that would
  pass a cap is not sent: the run stops with status `failed` and the cap's message (the check-in falls back
  to its template text).
- After the call the row is settled to the real cost. A call cut off before it reports usage (client
  disconnect, cancel, an error after output began) keeps its reservation as its charge. Only a call the API
  refused outright when the stream was opened (HTTP 400, 401, 403, 404, 413, 422 or 429, on the first
  attempt) is charged $0. A network failure, a timeout, a 5xx, or a 4xx after a retry keeps the
  reservation, since the API may have processed the request or an earlier attempt. The Anthropic client is
  built with SDK retries off (`max_retries=0`), so one call is one attempt (plus the server-side fallback
  it reserved for); a failed call fails the turn and a new message reserves again. When the API refuses the
  fallback parameter, the request is sent again without it only after a definite first-attempt 400, and the
  pair is free only if the second request is a definite rejection too.
- Remaining limit: `count_tokens` is the API's own estimate for the primary model (a fallback model may
  tokenize the same input into more tokens), and the overhead the API adds to a request is covered only by
  the margin (or the byte bound's slack). If a call still settles above its reservation the
  server logs a warning, records the true cost, and refuses every later call that day once the spend has
  reached a cap, so a cap can be passed by at most that one call's overrun.
- Spend is dated when each call is sent, so a run that crosses 00:00 UTC pays into the new day.
- Ledger rows hold no content (time, kind, model, amounts, and plain user, project and run ids without
  foreign keys), so deleting a project or run never resets the caps. Account deletion nulls their `user_id`
  (`services/spend_ledger.py: unlink_user`, under the ledger lock; a call reserved for an account that no
  longer exists is recorded without the id, so a run still streaming cannot write it back); the rest is
  non-personal accounting of the API key.

Because a reservation is the worst case, a cap admits a new call only while spend + that call's worst case
fits. The 429 check before a run uses the least its first call can reserve (`max_tokens` output at the agent
model's price, plus the fallback attempt's output for Opus 5.5 and Sonnet 5.5: $0.72 on Opus 5.5), so a run that could not make even one call is refused up front instead of starting and
failing. The first start after this ledger was added seeds it once from today's `agent_run` costs and the last
hour's run starts, under the ledger lock, so API processes starting together seed it once. With the defaults
an Opus 5.5 call reserves about $0.85 to $1.10 when `count_tokens` answers (10,000 to 30,000 input tokens),
so new agent calls stop once roughly $1.90 to $2.15 of the $3.00 global budget is spent; with the byte bound
alone (logged as a warning when `count_tokens` fails) the reservation is several times larger: about
$11.25 per million characters of request on Opus 5.5, so past roughly 200,000 characters of conversation a
single call no longer fits the $3.00 cap. The reservation grows with the conversation. With the defaults the
global cap is below the project cap, so the global cap is the one a single busy project meets first.

## Admin  (lane B)
| GET | /admin/agents | (faculty/admin) | agent configs |
| PUT | /admin/agents/{key} | `{system_prompt?, model?, effort?, tools?, max_steps?, enabled?}` (faculty/admin) | config |
| POST | /admin/agents/{key}/reset | (admin) | config restored from seeds/agents.yaml |
| GET | /admin/tools | (faculty/admin) | `[{name, description, requires_approval, input_schema}]` sorted by name (`app/agents/tools/registry.py: list_tools()`) |
| GET | /faculty/overview | (faculty/admin) | all projects with health, progress, last review score, runs cost |
| GET | /projects/{id}/nudges | `?unread=true` | list (newest first); PATCH /projects/{id}/nudges/{nid} `{read}` |
| GET | /stats/usage | `?days=30` (1-366) (faculty/admin) | tokens and cost by agent and day |

## Lane A notes (behaviour the UI can rely on)

- Applying data never moves `project.status` backwards (ideation < scoped < planned < in_progress < completed).
  Changing a milestone's status moves the project to at least `in_progress`.
- Accepting a plan keeps the status of a milestone that has the same key and title as before, and re-links
  submissions to the new milestone with the same key (others are unlinked).
- Plan payloads are checked for unique keys, known `depends_on` / `critical_path` keys, no cycles and
  `due_date >= start_date`; fractional `effort_hours` / `slack_days` / `feasibility_score` are rounded.
- `progress_pct` = done effort hours / total effort hours (each milestone counts equally if none has effort).
- Submission objects: `{id, project_id, milestone_id, stage, kind, title, url, has_file, text_chars,
  text_preview, created_by, created_at}` (+ `text` on create and on the single-submission GET). PDF text has
  `[page N]` markers and ends with a `[truncated: ...]` line when the 200k-character or 300-page cap is hit.
- `/faculty/overview` rows: `{id, title, course, owner, team_size, member_count, status, health, start_date,
  deadline, progress_pct, next_milestone, open_nudges, pending_proposals, last_review{id, overall_score,
  verdict, created_at}, last_review_score, runs_count, runs_cost_usd, last_checkin_at}`.
- Checklists edited through the API are flagged `customized` and are never overwritten by the YAML seeder.
- `plan.ics`: one all-day VEVENT per milestone from `start_date` to `due_date` (DTEND exclusive); UIDs are
  stable per project and milestone key, so re-importing updates events.
