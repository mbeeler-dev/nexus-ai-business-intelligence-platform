/** Mirrors backend/app/schemas.py. */

export type Unit = "currency" | "percent" | "number" | "ratio" | "days";
export type Comparison = "year" | "previous";
export type Role = "viewer" | "analyst" | "admin" | "owner";

export interface Me {
  name: string;
  email: string;
  role: Role;
  organization: { name: string; currency: string; is_synthetic: boolean };
}

export interface Period {
  start: string;
  end: string;
}

export interface Figure {
  label: string;
  value: number;
  unit: Unit;
}

export interface Metric {
  key: string;
  label: string;
  unit: Unit;
  value: number | null;
  unavailable_reason: string | null;
  comparison_value: number | null;
  change: number | null;
  change_kind: "relative" | "points" | "absolute";
  higher_is_better: boolean;
  formula: string;
  inputs: Figure[];
  sources: string[];
  notes: string[];
}

export interface Summary {
  period: Period;
  comparison_period: Period | null;
  history: Period;
  metrics: Metric[];
}

export interface SeriesPoint {
  start: string;
  end: string;
  days: number;
  partial: boolean;
  net_revenue: number;
  gross_profit: number;
  ad_spend: number;
  operating_expenses: number;
  operating_profit: number;
  orders: number;
  sessions: number;
}

export interface Series {
  period: Period;
  interval: "day" | "week" | "month";
  points: SeriesPoint[];
}

export interface ChannelRow {
  channel: string;
  orders: number;
  sessions: number;
  conversion_rate: number | null;
  net_revenue: number;
  gross_profit: number;
  ad_spend: number;
  contribution: number;
  roas: number | null;
}

export interface CategoryRow {
  category: string;
  net_revenue: number;
  comparison_revenue: number | null;
  change: number | null;
}

export interface Breakdown {
  period: Period;
  comparison_period: Period | null;
  channels: ChannelRow[];
  categories: CategoryRow[];
}

export interface Forecast {
  points: {
    week_end: string;
    actual: number | null;
    forecast: number | null;
    low: number | null;
    high: number | null;
  }[];
  horizon_weeks: number;
  horizon_total: number;
  models: {
    name: string;
    description: string;
    wape: number;
    selected: boolean;
  }[];
  backtest_origins: number;
  interval_note: string;
  limitations: string[];
}

export interface Insight {
  id: string;
  severity: "critical" | "warning" | "positive";
  title: string;
  detail: string;
  evidence: Figure[];
  rule: string;
}

export interface Insights {
  period: Period;
  method: "rules";
  insights: Insight[];
}

export interface Answer {
  answered: boolean;
  method: "deterministic";
  text: string;
  period: Period | null;
  figures: Figure[];
  formula: string | null;
  suggestions: string[];
}

export interface Decision {
  id: number;
  title: string;
  rationale: string;
  decided_on: string;
  decided_by: string;
}

export interface DataProfile {
  history: Period | null;
  is_synthetic: boolean;
  tables: { table: string; rows: number }[];
}

export interface AuditEntry {
  id: number;
  action: string;
  detail: Record<string, string | number | boolean | null>;
  created_at: string;
}

export interface KnowledgeDocument {
  id: number;
  title: string;
  filename: string;
  kind: string;
  size_bytes: number;
  min_role: Role;
  details: Record<string, string | number>;
  is_synthetic: boolean;
  embedding_model: string;
  uploaded_by: string;
  created_at: string;
  passages: number;
  suspicious_passages: number;
}

export interface Passage {
  id: number;
  location: string;
  text: string;
  suspicious: boolean;
}

export interface DocumentDetail {
  document: KnowledgeDocument;
  content: Passage[];
}

export interface PassageHit extends Passage {
  document_id: number;
  title: string;
  kind: string;
  similarity: number;
  meaning_place: number | null;
  word_place: number | null;
}

export interface Evaluation {
  answerable: number;
  unanswerable: number;
  scores: {
    mode: "hybrid" | "keyword" | "semantic";
    first: number;
    top_five: number;
    mean_reciprocal_rank: number;
    declined: number;
  }[];
  cases: {
    question: string;
    expected_document: string | null;
    rank: number | null;
    returned: string | null;
    passed: boolean;
  }[];
}

export type StatementKind = "fact" | "calculation" | "assumption" | "recommendation" | "unverified";

export interface Source {
  id: string;
  type: "document" | "data";
  title: string;
  detail: string;
  document_id: number | null;
  url: string | null;
  text: string | null;
  figures: Figure[];
}

export interface AssistantAnswer {
  statements: { kind: StatementKind; text: string; sources: string[] }[];
  sources: Source[];
  tools: {
    name: string;
    arguments: Record<string, unknown>;
    ok: boolean;
    ms: number;
  }[];
  note: string | null;
  error: string | null;
}

export interface AssistantMessage {
  id: number;
  conversation_id: number;
  question: string;
  answer: AssistantAnswer;
  mode: "deterministic" | "live";
  model: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  cost_usd: number | null;
  latency_ms: number;
  created_at: string;
}

export interface Conversation {
  id: number;
  title: string;
  updated_at: string;
}

export interface AssistantStatus {
  mode: "deterministic" | "live";
  provider: string | null;
  model: string | null;
  note: string;
}

export type Action = "log_decision" | "send_email";
export type RunStatus = "queued" | "running" | "completed" | "failed" | "cancelled";
export type RunKind = "team" | "research";

export interface AgentSettings {
  enabled: boolean;
  max_retries: number;
  max_rounds: number;
  token_budget: number;
  model: string | null;
}

export interface Agent {
  key: string;
  title: string;
  role: string;
  tools: { name: string; description: string }[];
  actions: Action[];
  input_schema: object;
  output_schema: object;
  settings: AgentSettings;
  working: boolean;
  stats: {
    completed: number;
    failed: number;
    retried: number;
    average_seconds: number | null;
    tokens: number;
    cost_usd: number | null;
    verified_statements: number;
    checked_statements: number;
  };
}

export interface Workforce {
  paused: boolean;
  mode: "deterministic" | "live";
  model: string | null;
  agents: Agent[];
}

export interface Run {
  id: number;
  kind: RunKind;
  objective: string;
  status: RunStatus;
  cancel_requested: boolean;
  requested_by: string;
  mode: "deterministic" | "live";
  answer: AssistantAnswer | null;
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface RunEvent {
  id: number;
  kind:
    | "started"
    | "finished"
    | "failed"
    | "retried"
    | "tool"
    | "assigned"
    | "handed"
    | "proposed"
    | "blocked";
  agent: string;
  target: string | null;
  text: string;
  created_at: string;
}

export interface AgentTask {
  id: number;
  agent: string;
  instruction: string;
  status: RunStatus;
  attempts: number;
  output:
    | (AssistantAnswer & {
        assignments: { agent: string; instruction: string }[];
        flags: { statement: number; reason: string }[];
      })
    | null;
  error: string | null;
  model: string | null;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number | null;
  started_at: string;
  finished_at: string | null;
}

export interface PlannedAction {
  node: string;
  label: string;
  action: string;
  account: string | null;
  items: { to: string; subject: string; body: string; rows: Row[] }[];
}

export interface Approval {
  id: number;
  /** One of these two says what asked. */
  run_id: number | null;
  workflow_run_id: number | null;
  agent: string;
  payload:
    | { action: Action; title: string; text: string; recipient: string }
    | {
        action: "workflow";
        workflow_id: number;
        title: string;
        text: string;
        actions: PlannedAction[];
      };
  status: "pending" | "approved" | "rejected" | "expired";
  created_at: string;
  expires_at: string;
  decided_by: string | null;
  decided_at: string | null;
  note: string | null;
  result: string | null;
}

export interface RunDetail {
  run: Run;
  tasks: AgentTask[];
  events: RunEvent[];
  approvals: Approval[];
}

export interface ResearchSources {
  allowed_hosts: string[];
  sources: KnowledgeDocument[];
}

export type ModelKind = "churn" | "leads" | "segments";

export interface Candidate {
  name: string;
  description: string;
  auc: number;
  average_precision: number;
  brier: number;
  used: boolean;
}

export interface Evaluation {
  trained_rows: number;
  tested_rows: number;
  trained_on: Period;
  tested_on: Period;
  base_rate: number;
  top_tenth_rate: number;
  candidates: Candidate[];
  auc_low: number;
  auc_high: number;
  gain_low: number;
  gain_high: number;
  calibration: { predicted: number; actual: number; rows: number }[];
  importance: { label: string; auc_drop: number }[];
  passed: boolean;
}

export interface Model {
  kind: ModelKind;
  predicts: string;
  limitations: string[];
  shown_version: number | null;
  in_use: boolean;
  classifier: Evaluation | null;
  segments: {
    customers: number;
    chosen: number;
    options: { groups: number; separation: number; stability: number }[];
    passed: boolean;
  } | null;
  versions: {
    version: number;
    status: "active" | "retired" | "rejected";
    data_through: string;
    trained_by: string;
    created_at: string;
  }[];
}

export interface Driver {
  label: string;
  value: string;
  effect: number;
}

export interface Churn {
  as_of: string;
  outcome_days: number;
  customers: number;
  expected_lost: number;
  spend_at_risk: number;
  late_after: number;
  rows: {
    customer_id: number;
    name: string;
    orders: number;
    spend: number;
    probability: number;
    spend_at_risk: number;
    drivers: Driver[];
  }[];
}

export interface LeadScores {
  as_of: string;
  rows: {
    lead_id: number;
    company: string;
    source: string;
    industry: string;
    created_on: string;
    value: number;
    probability: number;
    expected_value: number;
    drivers: Driver[];
  }[];
}

export interface Segments {
  as_of: string;
  rows: {
    name: string;
    customers: number;
    spend: number;
    spend_share: number;
    typical_recency: number;
    typical_orders: number;
    typical_spend: number;
  }[];
}

export interface Pipeline {
  period: Period;
  open_leads: number;
  open_value: number;
  won: number;
  lost: number;
  win_rate: number | null;
  sources: { lead_source: string; closed: number; win_rate: number }[];
}

export interface SpendResponse {
  channel: string;
  weeks: number;
  recent_spend: number;
  average_return: number;
  next_dollar: number;
  low: number;
  high: number;
  verdict: "room to grow" | "past the useful level" | "unclear";
}

export interface Marketing {
  as_of: string;
  history: Period;
  recent: Period;
  campaigns: {
    id: number;
    name: string;
    channel: string;
    start: string;
    end: string;
    budget: number;
    spend: number;
    elapsed: number;
    projected_spend: number;
    pace: "on track" | "over" | "under" | "ended";
    orders: number;
    net_revenue: number;
    contribution: number;
    roas: number | null;
  }[];
  response: SpendResponse[];
  limitations: string[];
}

export interface Statement {
  months: string[];
  lines: { label: string; kind: "amount" | "total" | "share"; values: (number | null)[] }[];
}

export interface Anomalies {
  period: Period;
  findings: {
    subject: string;
    start: string;
    end: string;
    actual: number;
    expected: number;
    change: number;
    strength: number;
    unit: Unit;
    basis: string;
  }[];
  scores: {
    name: string;
    description: string;
    test: string;
    planted: number;
    caught: number;
    flagged_untouched: number;
  }[];
  rule: string;
  limitations: string[];
}

export interface Scenario {
  ad_budget: number;
  price: number;
  conversion: number;
  staffing: number;
  acquisition_cost: number;
  retention: number;
  operating_expenses: number;
  price_response: number;
  ad_response: number;
}

export interface Outcome {
  orders: number;
  new_customers: number;
  net_revenue: number;
  cost_of_goods: number;
  ad_spend: number;
  staffing: number;
  other_expenses: number;
  profit: number;
  cost_per_paid_customer: number | null;
  break_even_orders: number | null;
  break_even_revenue: number | null;
}

interface UncertainRange {
  low: number;
  middle: number;
  high: number;
}

export interface Simulation {
  history: Period;
  recorded: Outcome;
  scenario: Outcome;
  added_spending: number;
  added_profit: number;
  return_on_added: number | null;
  draws: number;
  revenue_range: UncertainRange;
  profit_range: UncertainRange;
  chance_of_loss: number;
  chance_of_gain: number | null;
  histogram: { start: number; end: number; share: number }[];
  sensitivity: { key: string; label: string; decrease: number; increase: number }[];
  assumptions: {
    label: string;
    value: string;
    distribution: string;
    origin: string;
    reason: string;
  }[];
  limitations: string[];
}

// --- Workflows -------------------------------------------------------------------------

export type Row = Record<string, string | number | boolean | null>;
export type Branch = "next" | "yes" | "no" | "error";
export type StepKind =
  "trigger" | "data" | "transform" | "condition" | "ai" | "approval" | "action" | "notify";

/** The settings of one step. Which ones exist depends on its type; the API checks them. */
export interface Step {
  id: string;
  type: StepKind;
  label: string;
  position: { x: number; y: number };
  [setting: string]: unknown;
}

export interface WorkflowGraph {
  nodes: Step[];
  edges: { source: string; target: string; branch: Branch }[];
}

export interface Problem {
  node: string | null;
  message: string;
}

export interface WorkflowRun {
  id: number;
  workflow_id: number;
  version: number;
  trigger: string;
  status: "queued" | "running" | "waiting" | "completed" | "failed" | "cancelled";
  cancel_requested: boolean;
  requested_by: string;
  mode: "deterministic" | "live";
  error: string | null;
  created_at: string;
  finished_at: string | null;
}

export interface Workflow {
  id: number;
  name: string;
  description: string;
  graph: WorkflowGraph;
  version: number;
  enabled: boolean;
  template: string | null;
  minutes_saved: number | null;
  next_run_at: string | null;
  has_webhook_secret: boolean;
  saved_by: string;
  updated_at: string;
  problems: Problem[];
  last_run: WorkflowRun | null;
}

export interface StepRun {
  node: string;
  status: "running" | "waiting" | "completed" | "failed" | "skipped";
  branch: Branch | null;
  attempts: number;
  output: {
    rows?: Row[];
    text?: string;
    note?: string;
    agent_run_id?: number;
    approval_id?: number;
    deliveries?: { to: string; status: string; result: string | null }[];
  };
  error: string | null;
  model: string | null;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number | null;
  started_at: string;
  finished_at: string | null;
}

export interface WorkflowRunDetail {
  run: WorkflowRun;
  graph: WorkflowGraph;
  steps: StepRun[];
}

export interface Catalog {
  sources: {
    key: string;
    title: string;
    description: string;
    fields: Record<string, string>;
    service: string | null;
    ready: boolean;
  }[];
  actions: { key: string; service: string | null; account: string | null }[];
  templates: { key: string; name: string; description: string }[];
  mode: "deterministic" | "live";
}

export interface Notification {
  id: number;
  workflow_id: number;
  workflow_run_id: number;
  title: string;
  text: string;
  created_at: string;
}

export interface Automation {
  workflows: number;
  enabled: number;
  in_progress: number;
  completed: number;
  failed: number;
  minutes_saved: number | null;
  without_estimate: number;
}

// --- Integrations ----------------------------------------------------------------------

export interface Connector {
  key: string;
  title: string;
  description: string;
  setup: string;
  inputs: { name: string; label: string; secret: boolean; hint: string }[];
  google: boolean;
  blocked: string | null;
  connection: {
    status: "connected" | "failed";
    account: string | null;
    error: string | null;
    connected_by: string;
    tested_at: string;
  } | null;
}

export interface ImportKind {
  kind: string;
  title: string;
  effect: string;
  columns: string[];
  example: string;
}

export interface ImportPreview {
  rows: number;
  added: number;
  updated: number;
  unchanged: number;
  problems: { line: number; message: string }[];
  problem_count: number;
  sample: Row[];
}

export interface Integrations {
  local_records: number;
  connectors: Connector[];
  imports: ImportKind[];
  history: {
    id: number;
    kind: string;
    filename: string;
    added: number;
    updated: number;
    unchanged: number;
    imported_by: string;
    created_at: string;
  }[];
}

// --- Observatory -----------------------------------------------------------------------

/** A count and what it is out of. */
export interface Portion {
  count: number;
  of: number;
}

export type WorkKind = "assistant" | "agents" | "workflows";

export interface Observatory {
  days: number;
  work: {
    kind: WorkKind;
    completed: number;
    failed: number;
    median_ms: number | null;
    slow_ms: number | null;
  }[];
  daily: { day: string; completed: number; failed: number; tokens: number }[];
  models: {
    model: string | null;
    calls: number;
    failed: number;
    median_ms: number | null;
    tokens: number;
    cost_usd: number;
    unpriced: number;
    unsupported: Portion;
  }[];
  approvals: {
    approved: number;
    rejected: number;
    expired: number;
    pending: number;
    median_minutes: number | null;
  };
  workflows: {
    name: string;
    runs: number;
    completed: number;
    failed: number;
    median_ms: number | null;
  }[];
  failures: { kind: WorkKind; error: string; count: number; latest: string }[] | null;
}

export type TestGroup =
  "figures" | "analysis" | "documents" | "unanswerable" | "safety" | "open" | "agents";

export interface TestRun {
  id: number;
  status: "running" | "completed" | "failed" | "cancelled";
  mode: "live" | "deterministic";
  model: string | null;
  dataset_version: string;
  started_by: string;
  created_at: string;
  finished_at: string | null;
  error: string | null;
  total: number;
  done: number;
  passed: Portion;
  errors: number;
  skipped: number;
  to_review: number;
  cited: Portion;
  unsupported: Portion;
  groups: { group: TestGroup; passed: Portion }[];
  median_ms: number | null;
  slowest_ms: number | null;
  tokens: number;
  cost_usd: number | null;
  compared_with: number | null;
  regressions: string[];
}

export interface TestRunDetail extends TestRun {
  results: {
    id: string;
    group: TestGroup;
    question: string;
    expected: string;
    outcome: "passed" | "failed" | "error" | "skipped" | "review";
    reason: string;
    statements: { kind: StatementKind; text: string }[];
    cited: boolean | null;
    ms: number;
  }[];
}

export interface TestRuns {
  questions: number;
  dataset_version: string;
  model: string | null;
  can_start: boolean;
  runs: TestRun[];
}
