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

/** `next_milestone` shape is not pinned down by API.md; accept an object or a plain title. */
export type NextMilestone = { id?: number; key?: string; title: string; due_date?: string } | string | null;

export interface ProjectSummary {
  id: number;
  title: string;
  course: string;
  status: ProjectStatus;
  health: Health;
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
  updated_at: string;
}

export interface ChecklistInput {
  slug: string;
  name: string;
  description: string;
  items: ChecklistItem[];
}

export type SubmissionKind = "pdf" | "github" | "text" | "url";

export interface Submission {
  id: number;
  project_id: number;
  milestone_id: number | null;
  stage: string;
  kind: SubmissionKind;
  title: string;
  file_path: string | null;
  url: string | null;
  text: string;
  created_by: number | null;
  created_at: string;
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

export interface ProjectDetail extends Project {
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
  cost_usd: number;
  error: string | null;
  started_at: string;
  finished_at: string | null;
}

export type StepType = "thinking" | "text" | "tool_call" | "tool_result" | "delegate" | "proposal" | "error";

export interface AgentStep {
  id: number;
  run_id: number;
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
  project_id: number;
  role: "user" | "assistant";
  content: string;
  agent: string | null;
  run_id: number | null;
  created_at: string;
}

export interface FacultyProjectRow {
  id: number;
  title: string;
  course: string;
  status: ProjectStatus;
  health: Health;
  progress_pct: number;
  deadline: string;
  last_review_score: number | null;
  runs_cost_usd: number;
  team: string[];
  open_nudges?: number;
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
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
}

export interface UsageStats {
  by_agent: UsageByAgent[];
  by_day: UsageByDay[];
}

/* ---------- SSE (docs/ARCHITECTURE.md "SSE event contract") ---------- */

export type AgentEvent =
  | { type: "run_started"; data: { run_id: number; agent: string; model: string } }
  | { type: "thinking"; data: { text: string } }
  | { type: "text"; data: { delta: string } }
  | { type: "tool_call"; data: { step_id: number | string; tool: string; input: Record<string, unknown> } }
  | {
      type: "tool_result";
      data: { step_id: number | string; tool: string; ok: boolean; summary: string; output?: unknown; latency_ms?: number };
    }
  | { type: "delegate"; data: { to_agent: string; task: string; child_run_id: number } }
  | { type: "proposal"; data: { proposal_id: number; kind: "scope" | "plan"; title: string } }
  | { type: "usage"; data: { input_tokens: number; output_tokens: number; cost_usd: number } }
  | { type: "run_finished"; data: { run_id: number; status: RunStatus; final_text: string } }
  | { type: "error"; data: { message: string } };

export type AgentEventType = AgentEvent["type"];
