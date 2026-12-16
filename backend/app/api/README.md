# backend/app/api - REST and SSE routers

Every router carries its own prefix. All are registered in `create_app()` in `backend/app/main.py`.
`main.py` itself serves `GET /api/health` and `GET /api/ready`.

| File | Prefix | What it serves |
|---|---|---|
| `auth.py` | `/api/auth` | `POST /register`, `POST /login`, `GET /me` |
| `account.py` | `/api/account` | `GET /export` (your data), `DELETE ""` (erase your account) |
| `projects.py` | `/api/projects` | list, create, get, patch, delete a project; `/{id}/members`; `/{id}/nudges` |
| `scope.py` | `/api/projects/{project_id}/scope` | scope versions: list, create, `/{version_id}/accept` |
| `datasets.py` | `/api/projects/{project_id}` | `/datasets` (list, patch, delete) and `/papers` (list, delete) |
| `plan.py` | `/api/projects/{project_id}` | `/milestones` (list, patch) and `/plan.ics` calendar export |
| `proposals.py` | `/api/projects/{project_id}/proposals` | list, `/{proposal_id}/accept`, `/{proposal_id}/reject` |
| `submissions.py` | `/api` | `POST/GET /projects/{id}/submissions`, `/projects/{id}/reviews`, `GET /reviews/{review_id}` |
| `checklists.py` | `/api/checklists` | list, get, create, put, delete review rubrics (writes: faculty and admins) |
| `faculty.py` | `/api/faculty` | `GET /overview`: every project at a glance |
| `agents_routes.py` | `/api` | SSE runs: `POST /projects/{id}/chat`, `/projects/{id}/agents/{agent}/run`, `/projects/{id}/submissions/{sid}/review`; `POST /projects/{id}/checkin`; `/projects/{id}/runs`, `/runs/{run_id}`, `/runs/{run_id}/events`; `/admin/agents`, `/admin/agents/{key}/reset`, `/admin/tools`; `/stats/usage` |
| `insights.py` | `/api` | ML: `/projects/{id}/insights`, `/projects/{id}/ml/scores`, `/faculty/similar-projects`, `/evals/latest` |
| `trained_models.py` | `/api/ml` | `POST /research-area`, `POST /task-types`, `GET /trained-models` |
| `public.py` | `/api/public` | no sign-in: `GET /stats`, `GET /agents` for the landing page |
| `ops.py` | `/api/cron` | `POST /checkin`, weekly check-in; needs `Authorization: Bearer <CRON_SECRET>`, 404 without `CRON_SECRET` |

`deps.py` is not a router. It holds the shared dependencies: `SessionDep`, `CurrentUser`, `StaffUser`
(faculty or admin), `AdminUser`, `ProjectDep` (404 for a project you may not see) and `get_child_or_404`.

`agents_routes.py` is included with `limit_agent_runs_by_ip` (`AGENT_RUN_RATE_LIMIT_IP` runs per client IP per hour);
its limits come from `config.py` (`chat_max_chars`, `sse_ping_seconds`, `agent_history_turns`).
To add an endpoint: add a function with `@router.get/post/...` to the right file. A new file needs a
`router = APIRouter(prefix=...)` and an entry in the router list in `main.py`.
