# ProjectPilot - REST API contract

Base path `/api`. JSON everywhere. Auth: `Authorization: Bearer <jwt>` (from `/api/auth/login` or `/register`).
Errors: `{"detail": "..."}` with 400/401/403/404/409/422. Dates are ISO `YYYY-MM-DD`, timestamps ISO 8601 UTC.
A user sees a project if they own it, are a member, or are faculty/admin; otherwise 404.

## Auth  (lane A)
| Method | Path | Body | Returns |
|---|---|---|---|
| POST | /auth/register | `{email, name, password, role?}` (role student by default; faculty needs `FACULTY_INVITE_CODE`) | `{token, user}` |
| POST | /auth/login | `{email, password}` | `{token, user}` |
| GET | /auth/me | - | `user` (`{id, email, name, role}`) |

## Projects  (lane A)
| GET | /projects | - | list of project summaries `{id,title,course,status,health,deadline,progress_pct,next_milestone,open_nudges}` |
| POST | /projects | `{title, idea, course?, domain?, team_size?, weekly_hours?, start_date, deadline, github_url?, checklist_id?}` | project |
| GET | /projects/{id} | - | full project + `scope` (latest accepted or latest), `milestones`, `datasets`, `papers`, `latest_review`, `nudges`, `pending_proposals` |
| PATCH | /projects/{id} | any editable field | project |
| DELETE | /projects/{id} | - | 204 |
| POST | /projects/{id}/members | `{email}` | 201 |

## Scope  (lane A)
| GET | /projects/{id}/scope | - | list of scope versions (newest first) |
| POST | /projects/{id}/scope | scope fields (user edit) | new version, `created_by="user"`, accepted |
| POST | /projects/{id}/scope/{version_id}/accept | - | version |

## Datasets and papers  (lane A)
| GET | /projects/{id}/datasets | - | list |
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
| POST | /projects/{id}/proposals/{pid}/accept | optional edited `payload` | applied result |
| POST | /projects/{id}/proposals/{pid}/reject | - | proposal |

Payloads (written by lane B tools, applied by lane A `app/services/proposals.py: apply_proposal`):
- `kind="scope"`: `{problem_statement, objectives[], in_scope[], out_of_scope[], deliverables[], success_metrics[], risks[{risk,likelihood,impact,mitigation}], feasibility_score, feasibility_notes}` -> new accepted ScopeVersion, project.status=scoped.
- `kind="plan"`: `{summary, fits_deadline, critical_path[keys], milestones[{key,title,description,deliverables[],depends_on[],effort_hours,start_date,due_date,on_critical_path,slack_days,checklist_item_ids[]}]}` -> replaces the project milestones, project.status=planned.

## Checklists  (lane A)
| GET | /checklists | - | list |
| GET | /checklists/{id} | - | checklist |
| POST | /checklists | `{slug,name,description,items[]}` (faculty/admin) | checklist |
| PUT | /checklists/{id} | same (faculty/admin) | checklist |
| DELETE | /checklists/{id} | (admin) | 204 |
Item: `{id, title, description, stage: proposal|midterm|final|any, weight: number, evidence: string}`.

## Submissions and reviews  (lane A stores; lane B runs the reviewer)
| POST | /projects/{id}/submissions | multipart: `kind` (pdf/github/text/url), `title?`, `stage?`, `milestone_id?`, `file?`, `url?`, `text?` | submission (PDF text extracted with pypdf) |
| GET | /projects/{id}/submissions | - | list |
| GET | /projects/{id}/reviews | - | list (newest first) |
| GET | /reviews/{rid} | - | review |

## Agents and runs  (lane B)
| POST | /projects/{id}/chat | `{message, agent?: "mentor"}` | `text/event-stream` (see ARCHITECTURE.md SSE contract) |
| GET | /projects/{id}/chat | - | chat history |
| POST | /projects/{id}/agents/{agent}/run | `{task}` (scope/datasets/planner) | `text/event-stream` |
| POST | /projects/{id}/submissions/{sid}/review | `{checklist_id?}` | `text/event-stream` (reviewer) |
| POST | /projects/{id}/checkin | - | nudge (runs the autonomous check-in now) |
| GET | /projects/{id}/runs | - | runs with totals |
| GET | /runs/{run_id} | - | run + steps (trace) |

## Admin  (lane A)
| GET | /admin/agents | - | agent configs |
| PUT | /admin/agents/{key} | `{system_prompt?, model?, effort?, tools?, max_steps?, enabled?}` (faculty/admin) | config |
| POST | /admin/agents/{key}/reset | (admin) | config restored from seeds/agents.yaml |
| GET | /admin/tools | - | `[{name, description, requires_approval}]` (lane B exposes `app/agents/tools/registry.py: list_tools()`) |
| GET | /faculty/overview | (faculty/admin) | all projects with health, progress, last review score, runs cost |
| GET | /projects/{id}/nudges | - | list; PATCH /projects/{id}/nudges/{nid} `{read}` |
| GET | /stats/usage | (admin) | tokens and cost by agent and day |
