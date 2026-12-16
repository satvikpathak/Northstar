# backend/app/agents/tools - what the agents can call

Each tool registers itself with `@tool(name, description, input_schema)` (`registry.py`); modules are listed in `BUILTIN_TOOL_MODULES`.
"Agents" is the seeded list in `../seeds/agents.yaml` (an admin can change it on Admin > Agents).

| Tool | File | Agents (agents.yaml) |
|---|---|---|
| `get_project_state` | `project.py` | mentor, scope, datasets, planner |
| `get_checklist` | `project.py` | planner, reviewer |
| `delegate` | `delegate.py` (runs inside `runtime.py`, `_delegate`) | mentor |
| `classify_project` | `classify.py` (our trained models) | scope, datasets |
| `search_papers` | `papers.py` (OpenAlex) | scope, datasets |
| `search_arxiv` | `papers.py` (arXiv Atom API) | datasets |
| `search_hf_datasets`, `get_hf_dataset_card` | `huggingface.py` | datasets |
| `verify_url` | `web.py` (SSRF guard on every hop) | datasets |
| `save_dataset_candidate`, `save_paper` | `library.py` | datasets |
| `propose_scope` | `planning.py` (needs approval) | scope |
| `schedule_milestones` | `planning.py` (CPM scheduler) | planner |
| `propose_plan` | `planning.py` (needs approval) | planner |
| `read_submission`, `assess_item`, `finalize_review` | `review.py` | reviewer |
| `find_evidence` | `evidence.py` (local ML retrieval) | reviewer |
| `inspect_github_repo` | `github.py` | reviewer |

`propose_scope` and `propose_plan` (`requires_approval=True`) only create a draft `Proposal`; the team accepts or rejects it.

Errors (`ToolError`):
- Input is first checked against the schema (`validate_input`); a tool not in the agent's list is refused.
- A handler raises `ToolError("message")` for a failure the model can recover from (bad input, not found, upstream error).
  `_execute_tool` in `runtime.py` rolls back the session and returns the message as a `tool_result` with `is_error: true`; the run goes on.
- Any other exception is logged and returned the same way as "The tool failed unexpectedly (<ExceptionName>)."
