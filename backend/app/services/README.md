# backend/app/services - logic shared by routers, agents and the scheduler

- `checkin.py` - weekly autonomous check-in: `gather_facts`, `assess_health` (behind / at risk / on track, thresholds `checkin_*` in `config.py`), then a nudge: `template_message` by default, written by Claude (`llm_message`, prompt `NUDGE_SYSTEM_PROMPT`, cap `nudge_max_tokens`) when a key is set and the budget allows. Entry: `run_checkin`.
- `scheduler.py` - APScheduler in the API process; `start_scheduler` runs `run_all_checkins` on `CHECKIN_CRON` when `SCHEDULER_ENABLED` is true. In production the edge Worker calls `POST /api/cron/checkin` instead.
- `scheduler_cpm.py` - Critical Path Method: `schedule()` turns the planner's tasks, effort and dependencies into dates, slack and the critical path (pure functions, no I/O). Used by the `schedule_milestones` tool with `planner_buffer_pct`.
- `proposals.py` - `apply_proposal` / `reject_proposal`: writes an accepted scope or plan proposal (`save_scope_version`, `replace_plan`).
- `progress.py` - `progress_pct` (percent done, weighted by effort) and `next_milestone`.
- `ics.py` - iCalendar export of the plan: one all-day VEVENT per milestone (`GET /api/projects/{id}/plan.ics`).
- `pdf.py` - text from uploaded PDFs with `[page N]` markers, capped by `pdf_max_pages` and `pdf_max_chars`.
- `spend_ledger.py` - `reserve()` the worst-case cost of each model call before sending it, `settle()` to the real cost after; table `model_call_ledger`.
- `usage_limits.py` - the caps checked before a run: `max_daily_cost_usd_per_project`, `max_daily_cost_usd_global`, `max_runs_per_hour_per_user`.
- `rate_limit.py` - database-backed fixed-window rate limits (logins, registration, `limit_agent_runs_by_ip`); table `rate_limit_bucket`.

A cap or threshold is changed in `backend/app/config.py`, not here.
