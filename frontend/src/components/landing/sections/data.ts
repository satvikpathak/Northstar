/**
 * Facts the landing sections show. Every value is copied from the repository, with its source next to it, so a
 * reviewer can check it. Change a value only when its source changes.
 */

export const GITHUB_URL = "https://github.com/satvikpathak/ProjectPilot";
export const REFERENCE_URL =
  "https://www.linkedin.com/posts/rinkitadhana_worked-on-this-landing-page-animation-activity-7537563024732151808-XBEr";

/** Specialists the Mentor delegates to (backend/app/agents/seeds/agents.yaml). `approval`: their output is a
 *  proposal that waits for the team (requires_approval=True on propose_scope and propose_plan). */
export const SPECIALISTS = [
  { name: "Scope Refiner", does: "turns a rough idea into a SMART scope", approval: true },
  { name: "Dataset Scout", does: "finds real datasets and papers, checks every link", approval: false },
  { name: "Milestone Planner", does: "fits milestones to the real deadline", approval: true },
  { name: "Progress Reviewer", does: "scores submissions against the checklist", approval: false },
] as const;

/** Tool names per agent in backend/app/agents/seeds/agents.yaml (17 unique). */
export const AGENT_TOOLS = [
  "get_project_state", "delegate", "search_papers", "propose_scope", "search_hf_datasets", "get_hf_dataset_card",
  "search_arxiv", "verify_url", "save_dataset_candidate", "save_paper", "get_checklist", "schedule_milestones",
  "propose_plan", "read_submission", "inspect_github_repo", "assess_item", "finalize_review",
] as const;
export const AGENT_COUNT = 1 + SPECIALISTS.length;
export const APPROVAL_GATES = SPECIALISTS.filter((s) => s.approval).length;

/** Static: counted from the repository on 16 Dec 2026. */
export const PROOF = [
  { value: "229", label: "backend tests", source: "test functions in backend/tests, run against a scripted model" },
  { value: String(AGENT_TOOLS.length), label: "agent tools", source: `typed tools; ${APPROVAL_GATES} of them stop for the team's approval` },
  { value: "34", label: "checklist items", source: "in the 3 seeded faculty rubrics the Reviewer scores against" },
  { value: "30", label: "runs per hour", source: "per user, enforced by the server (default in backend/app/config.py)" },
] as const;
