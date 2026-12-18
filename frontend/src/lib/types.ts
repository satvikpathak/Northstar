/**
 * Types mirroring backend/app/models.py and docs/API.md.
 * Dates are ISO `YYYY-MM-DD` strings, timestamps ISO 8601 UTC strings.
 */

export type Role = "student" | "faculty" | "admin";
export type ProjectStatus = "ideation" | "scoped" | "planned" | "in_progress" | "completed";
export type Health = "on_track" | "at_risk" | "behind" | "unknown";
export type AgentKey = "mentor" | "scope" | "datasets" | "planner" | "reviewer";
export type Effort = "low" | "medium" | "high" | "xhigh" | "max";

export interface User {
  id: number;
  email: string;
  name: string;
  role: Role;
  /** A public read-only demo account (POST /api/demo/session). */
  demo?: boolean;
}

export interface AuthResponse {
  token: string;
  user: User;
}

export interface RegisterInput {
  email: string;
  name: string;
  password: string;
  role?: Role;
  invite_code?: string;
}

/** `GET /projects` and `GET /projects/{id}`: `{id, key, title, due_date, status}`; a plain title is tolerated. */
export type NextMilestone = { id?: number; key?: string; title: string; due_date?: string; status?: string } | string | null;

export interface ProjectSummary {
  id: number;
  owner_id?: number;
  title: string;
  course: string;
  status: ProjectStatus;
  health: Health;
  start_date?: string;
  deadline: string;
  progress_pct: number;
  next_milestone: NextMilestone;
  open_nudges: number;
}

export interface Project {
  id: number;
  owner_id: number;
  title: string;
  idea: string;
  course: string;
  domain: string;
  team_size: number;
  weekly_hours: number;
  start_date: string;
  deadline: string;
  github_url: string | null;
  checklist_id: number | null;
  status: ProjectStatus;
  health: Health;
  last_checkin_at: string | null;
  created_at: string;
  updated_at: string;
  progress_pct?: number;
}

export interface ProjectInput {
  title: string;
  idea: string;
  course?: string;
  domain?: string;
  team_size?: number;
  weekly_hours?: number;
  start_date: string;
  deadline: string;
  github_url?: string | null;
  checklist_id?: number | null;
}

export interface Risk {
  risk: string;
  likelihood: string;
  impact: string;
  mitigation: string;
}

export interface ScopeFields {
  problem_statement: string;
  objectives: string[];
  in_scope: string[];
  out_of_scope: string[];
  deliverables: string[];
  success_metrics: string[];
  risks: Risk[];
  feasibility_score: number;
  feasibility_notes: string;
}

export interface ScopeVersion extends ScopeFields {
  id: number;
  project_id: number;
  version: number;
  accepted: boolean;
  created_by: "agent" | "user" | string;
  created_at: string;
}

export type DatasetStatus = "suggested" | "shortlisted" | "rejected";

export interface DatasetCandidate {
  id: number;
  project_id: number;
  source: string;
  name: string;
  url: string;
  license: string;
  size: string;
  modality: string;
  description: string;
  fit_score: number;
  /** "ml": the hybrid reranker's score; "agent_estimate": no ML score yet, so the number is the agent's guess. */
  score_source?: "ml" | "agent_estimate";
  rationale: string;
  link_ok: boolean | null;
  verified_at: string | null;
  status: DatasetStatus;
  created_at: string;
}

export interface Paper {
  id: number;
  project_id: number;
  title: string;
  url: string;
  year: number | null;
  venue: string;
  authors: string;
  cited_by: number | null;
  summary: string;
  relevance: string;
  /** "ml" once the reranker scored the paper; papers carry no agent score. */
  score_source?: "ml" | null;
  created_at: string;
}

export type MilestoneStatus = "todo" | "in_progress" | "done";

export interface Milestone {
  id: number;
  project_id: number;
  key: string;
  title: string;
  description: string;
  deliverables: string[];
  depends_on: string[];
  effort_hours: number;
  start_date: string;
  due_date: string;
  on_critical_path: boolean;
  slack_days: number;
  checklist_item_ids: string[];
  status: MilestoneStatus;
  completed_at: string | null;
}

export type ChecklistStage = "proposal" | "midterm" | "final" | "any";

export interface ChecklistItem {
  id: string;
  title: string;
  description: string;
  stage: ChecklistStage;
  weight: number;
  evidence: string;
}

export interface Checklist {
  id: number;
  slug: string;
  name: string;
  description: string;
  items: ChecklistItem[];
  is_default: boolean;
  /** Edited through the API: the YAML seeder never overwrites it. */
  customized?: boolean;
  updated_at: string;
}

export interface ChecklistInput {
  slug: string;
  name: string;
  description: string;
  items: ChecklistItem[];
}

export type SubmissionKind = "pdf" | "github" | "text" | "url";

/** Lists carry `text_preview` (first 500 chars); `text` is only on create and on the single GET. */
export interface Submission {
  id: number;
  project_id: number;
  milestone_id: number | null;
  stage: string;
  kind: SubmissionKind;
  title: string;
  url: string | null;
  has_file: boolean;
  text_chars: number;
  text_preview: string;
  text?: string;
  created_by: number | null;
  created_at: string;
  /** Embedding index for the reviewer's evidence search (built in the background after upload). */
  index_status?: "none" | "indexing" | "indexed" | "failed" | "not_indexed";
}

export interface SubmissionInput {
  kind: SubmissionKind;
  title?: string;
  stage?: string;
  milestone_id?: number | null;
  file?: File | null;
  url?: string;
  text?: string;
}

export type ReviewItemStatus = "met" | "partial" | "missing" | "na";

export interface ReviewItem {
  item_id: string;
  title: string;
  status: ReviewItemStatus;
  score: number; // 0-1
  evidence: string;
  feedback: string;
}

export interface Review {
  id: number;
  project_id: number;
  submission_id: number;
  checklist_id: number;
  run_id: number | null;
  items: ReviewItem[];
  overall_score: number; // 0-100
  verdict: string;
  summary: string;
  strengths: string[];
  next_actions: string[];
  schedule_status: Health;
  status: "running" | "done" | "failed";
  created_at: string;
}

export interface PlanMilestonePayload {
  key: string;
  title: string;
  description: string;
  deliverables: string[];
  depends_on: string[];
  effort_hours: number;
  start_date: string;
  due_date: string;
  on_critical_path: boolean;
  slack_days: number;
  checklist_item_ids: string[];
}

export interface PlanPayload {
  summary: string;
  fits_deadline: boolean;
  critical_path: string[];
  milestones: PlanMilestonePayload[];
}

export type ProposalStatus = "draft" | "accepted" | "rejected";

interface ProposalBase {
  id: number;
  project_id: number;
  run_id: number | null;
  title: string;
  status: ProposalStatus;
  decided_by: number | null;
  decided_at: string | null;
  created_at: string;
}

export type ScopeProposal = ProposalBase & { kind: "scope"; payload: ScopeFields };
export type PlanProposal = ProposalBase & { kind: "plan"; payload: PlanPayload };
export type Proposal = ScopeProposal | PlanProposal;

export interface Nudge {
  id: number;
  project_id: number;
  kind: "checkin" | "deadline" | "review" | string;
  health: Health;
  title: string;
  body: string;
  data: Record<string, unknown>;
  read: boolean;
  created_at: string;
}

export interface ChecklistBrief {
  id: number;
  slug: string;
  name: string;
}

export interface ProjectDetail extends Project {
  progress_pct: number;
  next_milestone: NextMilestone;
  owner: User;
  members: User[];
  checklist: ChecklistBrief | null;
  scope: ScopeVersion | null;
  milestones: Milestone[];
  datasets: DatasetCandidate[];
  papers: Paper[];
  latest_review: Review | null;
  nudges: Nudge[];
  pending_proposals: Proposal[];
}

export interface AgentConfig {
  key: AgentKey | string;
  name: string;
  description: string;
  system_prompt: string;
  model: string;
  effort: Effort;
  tools: string[];
  max_steps: number;
  enabled: boolean;
  updated_at: string;
}

export type AgentConfigUpdate = Partial<Pick<AgentConfig, "system_prompt" | "model" | "effort" | "tools" | "max_steps" | "enabled">>;

export interface ToolInfo {
  name: string;
  description: string;
  requires_approval: boolean;
}

export type RunStatus = "running" | "done" | "failed" | "refused" | "step_limit";
export type RunTrigger = "chat" | "review" | "checkin" | "delegate" | "api";

export interface AgentRun {
  id: number;
  project_id: number | null;
  agent: AgentKey | string;
  parent_run_id: number | null;
  trigger: RunTrigger | string;
  model: string;
  task: string;
  status: RunStatus;
  final_text: string;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_write_tokens?: number;
  cost_usd: number;
  error: string | null;
  started_at: string;
  finished_at: string | null;
  duration_ms?: number | null;
  child_run_ids?: number[];
  /** This run plus every delegated descendant. */
  total_cost_usd?: number;
  total_tokens?: number;
}

export type StepType = "thinking" | "text" | "tool_call" | "tool_result" | "delegate" | "proposal" | "error" | "fallback";

export interface AgentStep {
  id: number;
  run_id?: number;
  idx: number;
  type: StepType;
  tool: string | null;
  payload: Record<string, unknown>;
  latency_ms: number | null;
  created_at: string;
}

export interface RunDetail extends AgentRun {
  steps: AgentStep[];
  children?: AgentRun[];
}

export interface RunTotals {
  runs: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
}

export interface RunsResponse {
  runs: AgentRun[];
  totals: RunTotals;
}

export interface ChatMessage {
  id: number;
  project_id?: number;
  role: "user" | "assistant";
  content: string;
  agent: string | null;
  run_id: number | null;
  created_at: string;
}

/** `GET /faculty/overview` row (docs/API.md "Lane A notes"). */
export interface FacultyProjectRow {
  id: number;
  title: string;
  course: string;
  owner: User;
  team_size: number;
  member_count: number;
  status: ProjectStatus;
  health: Health;
  start_date: string;
  deadline: string;
  progress_pct: number;
  next_milestone: NextMilestone;
  open_nudges: number;
  pending_proposals: number;
  last_review: { id: number; overall_score: number; verdict: string; created_at: string } | null;
  last_review_score: number | null;
  runs_count: number;
  runs_cost_usd: number;
  last_checkin_at: string | null;
}

export interface UsageByAgent {
  agent: string;
  runs: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
}

export interface UsageByDay {
  day: string;
  agent: string;
  runs?: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
}

export interface UsageStats {
  days?: number;
  by_agent: UsageByAgent[];
  by_day: UsageByDay[];
  totals?: Omit<UsageByAgent, "agent">;
}

/* ---------- SSE (docs/ARCHITECTURE.md "SSE event contract") ---------- */

/** The backend tags every event with the run it belongs to; older servers may not, so both are optional. */
export interface EventTag {
  run_id?: number;
  agent?: string;
}

/** Demo mode: the run that follows is a replay of a recorded real run (no API key is saved for the user). */
export interface RecordedInfo {
  label: string;
  agent: string;
  question: string;
  project_title: string;
  model: string;
  recorded_at: string;
  original_cost_usd: number;
  note: string;
  redactions_note?: string;
}

/** Your own model API key: only the provider, model and last 4 characters ever reach the browser. */
export interface AiKeyStatus {
  storage_configured: boolean;
  key: {
    provider: AiProvider["id"];
    model: string;
    last4: string;
    /** False when the server can no longer decrypt the saved key (its secret changed): save it again. */
    usable: boolean;
    created_at: string | null;
    updated_at: string | null;
  } | null;
}

export interface AiModelOption {
  id: string;
  label: string;
  note: string;
  input_per_mtok: number;
  output_per_mtok: number;
}

export interface AiProvider {
  id: "anthropic" | "openai" | "gemini";
  name: string;
  default_model: string;
  key_url: string;
  key_hint: string;
  steps: string[];
  degraded: string[];
  models: AiModelOption[];
}

export type AgentEvent =
  | { type: "recorded"; data: RecordedInfo }
  | { type: "run_started"; data: { run_id: number; agent: string; model: string; parent_run_id?: number | null; review_id?: number } }
  | { type: "thinking"; data: EventTag & { text: string } }
  | { type: "text"; data: EventTag & { delta: string } }
  | { type: "tool_call"; data: EventTag & { step_id: number | string; tool: string; input: Record<string, unknown> } }
  | {
      type: "tool_result";
      data: EventTag & { step_id: number | string; tool: string; ok: boolean; summary: string; output?: unknown; latency_ms?: number };
    }
  | { type: "delegate"; data: EventTag & { to_agent: string; task: string; child_run_id: number } }
  | { type: "proposal"; data: EventTag & { proposal_id: number; kind: "scope" | "plan"; title: string } }
  | { type: "usage"; data: EventTag & { input_tokens: number; output_tokens: number; cost_usd: number } }
  | { type: "run_finished"; data: EventTag & { run_id: number; status: RunStatus; final_text: string; error?: string | null } }
  | { type: "error"; data: EventTag & { message: string } }
  /** A refusal moved the turn to a fallback model (`sticky`: routed there directly after an earlier fallback). */
  | { type: "fallback"; data: EventTag & { from_model: string; to_model: string; category: string | null; sticky?: boolean } };

export type AgentEventType = AgentEvent["type"];
