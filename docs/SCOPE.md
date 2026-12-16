# ProjectPilot - Scope

## Problem

Final-year student teams lose weeks to the same problems: an idea that is too vague or too big, datasets
found late or with unusable licences, plans that ignore the real deadline, and feedback that arrives only at
the midterm. Supervisors cannot follow every team every week. ProjectPilot is an autonomous mentor that works
with a team for the whole project: it refines the scope, finds and ranks real datasets and papers, plans
milestones against the deadline, reviews submitted work against the course checklist, and checks in on every
project each week by itself.

The course asks for a meaningful AI/ML capability, not a thin interface over an LLM. ProjectPilot therefore
has two layers: LLM agents (Claude) that plan, search and write, and its own ML layer (a local open-source
embedding model with ranking, retrieval and classification on top) that scores, retrieves and checks, and is
evaluated on gold sets.

## MVP (in scope, done)

Everything below is implemented, tested (backend unit/API tests, a Playwright end-to-end test of the student
journey) and runs with `docker compose up`.

| Area | What works |
|---|---|
| Accounts | Student, faculty and admin roles; teams share a project |
| Scope | The Scope Refiner proposes a SMART scope with feasibility and risks; the team accepts, edits or rejects it; versions are kept |
| Datasets and papers | The Dataset Scout searches Hugging Face Hub, OpenAlex and arXiv, verifies every link and saves candidates with licence and size |
| ML: hybrid reranking | Every saved dataset and paper is scored locally (semantic similarity + BM25 + metadata priors); the score and its breakdown are shown on each dataset card |
| ML: novelty | The Scope page shows how close the saved related work is to the idea (Low / Medium / High novelty) and the nearest papers |
| ML: similar projects | Faculty see pairs of projects that look like overlaps or duplicates; students see only a count |
| Planning | The Milestone Planner writes a work breakdown; a deterministic critical-path scheduler fits it to the deadline; Gantt view and calendar (.ics) export |
| Reviews | Submissions as PDF, text, link or GitHub repository; the Progress Reviewer assesses each checklist item with verbatim evidence and the system computes the score |
| ML: evidence retrieval | The reviewer's `find_evidence` tool returns the best passages of the submission with page markers |
| ML: checklist prior | A local, LLM-free pre-classifier labels each checklist item likely met / unclear / likely missing; shown to the reviewer as a hint and next to its verdict in the report |
| Checklists | Faculty edit checklists; seeded with a capstone rubric, an ML rubric, an agentic-AI rubric and the NNDL lab guidelines (the course's four rules) |
| Autonomy | A weekly scheduled check-in rates each project's health and leaves a nudge |
| Transparency | Every agent run is traced step by step with tokens and cost; prompts, models and tools are editable on the Admin page |
| Evaluation | `evals/run_evals.py` measures the ML layer on hand-labelled gold sets; results are shown at `/evals` |

## Stretch goals (not done)

- Run the LLM-reviewer agreement evaluation (the harness exists; it needs an API key and budget).
- A larger, multi-annotator gold set and real (consented, anonymised) student reports instead of synthetic ones.
- Fine-tune a small cross-encoder reranker on the labels once there are enough of them.
- `pgvector` index for vector search when the cohort grows past a few thousand projects.
- OCR for scanned PDFs; non-English submissions (the embedding model is English-only).
- Email or LMS notifications for check-ins.

## Out of scope

- Writing the team's report or code (the mentor helps the team decide; it does not ghost-write).
- Grading: scores are feedback for the team and the supervisor, not marks.
- Training or hosting a large language model ourselves.
- Plagiarism detection beyond flagging similar project descriptions.

## Risks and how they are handled

| Risk | Mitigation |
|---|---|
| LLM invents datasets, papers or quotes | Datasets are saved only if the link verifies; papers come only from search tools; review quotes are checked verbatim against the submission; scope and plan changes wait for the team's approval |
| API cost or rate limits | Per-user run limits and a daily cost cap per project; prompt caching; cheaper models selectable per agent; the ML layer costs nothing per call |
| No network or API key during the demo | `LLM_FAKE=1` runs the whole product on a scripted model; the ML layer runs offline |
| Small, single-annotator gold sets | Numbers are reported with baselines and cross-validation, and the limits are stated next to them; thresholds fitted on the same data are marked in-sample |
| Student data privacy | Submissions stay on our server for the ML layer (local model); deleting a project erases its rows, embeddings and uploads |
