"""API contracts. frontend/src/lib/types.ts mirrors this file."""

import re
from datetime import date, datetime
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Unit = Literal["currency", "percent", "number", "ratio", "days"]
Comparison = Literal["year", "previous"]


class LoginIn(BaseModel):
    email: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=320)]
    password: Annotated[str, StringConstraints(max_length=200)]


class OrganizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    name: str
    currency: str
    is_synthetic: bool


class MeOut(BaseModel):
    name: str
    email: str
    role: Literal["viewer", "analyst", "admin", "owner"]
    organization: OrganizationOut


class Period(BaseModel):
    start: date
    end: date


class Figure(BaseModel):
    """One number a metric or insight was computed from."""

    label: str
    value: float
    unit: Unit


class Metric(BaseModel):
    key: str
    label: str
    unit: Unit
    value: float | None
    unavailable_reason: str | None = None
    comparison_value: float | None = None
    change: float | None = None
    change_kind: Literal["relative", "points", "absolute"]
    higher_is_better: bool
    formula: str
    inputs: list[Figure]
    sources: list[str]
    notes: list[str]


class SummaryOut(BaseModel):
    period: Period
    comparison_period: Period | None
    history: Period
    metrics: list[Metric]


class SeriesPoint(BaseModel):
    start: date
    end: date
    days: int
    partial: bool
    net_revenue: float
    gross_profit: float
    ad_spend: float
    operating_expenses: float
    operating_profit: float
    orders: int
    sessions: int


class SeriesOut(BaseModel):
    period: Period
    interval: Literal["day", "week", "month"]
    points: list[SeriesPoint]


class ChannelRow(BaseModel):
    channel: str
    orders: int
    sessions: int
    conversion_rate: float | None
    net_revenue: float
    gross_profit: float
    ad_spend: float
    contribution: float
    roas: float | None


class CategoryRow(BaseModel):
    category: str
    net_revenue: float
    comparison_revenue: float | None
    change: float | None


class BreakdownOut(BaseModel):
    period: Period
    comparison_period: Period | None
    channels: list[ChannelRow]
    categories: list[CategoryRow]


class ForecastPoint(BaseModel):
    week_end: date
    actual: float | None = None
    forecast: float | None = None
    low: float | None = None
    high: float | None = None


class ModelScore(BaseModel):
    name: str
    description: str
    wape: float
    selected: bool


class ForecastOut(BaseModel):
    points: list[ForecastPoint]
    horizon_weeks: int
    horizon_total: float
    models: list[ModelScore]
    backtest_origins: int
    interval_note: str
    limitations: list[str]


class Insight(BaseModel):
    id: str
    severity: Literal["critical", "warning", "positive"]
    title: str
    detail: str
    evidence: list[Figure]
    rule: str


class InsightsOut(BaseModel):
    period: Period
    method: Literal["rules"] = "rules"
    insights: list[Insight]


class QuestionIn(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]


class AnswerOut(BaseModel):
    answered: bool
    method: Literal["deterministic"] = "deterministic"
    text: str
    period: Period | None = None
    figures: list[Figure] = []
    formula: str | None = None
    suggestions: list[str] = []


class DecisionIn(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
    rationale: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)
    ]
    decided_on: date


class DecisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    rationale: str
    decided_on: date
    decided_by: str


class TableCount(BaseModel):
    table: str
    rows: int


class DataProfileOut(BaseModel):
    history: Period | None
    is_synthetic: bool
    tables: list[TableCount]


class AuditEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    action: str
    detail: dict[str, Any]
    created_at: datetime


AccessLevel = Literal["viewer", "analyst", "admin", "owner"]
SearchMode = Literal["hybrid", "keyword", "semantic"]


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    filename: str
    kind: str
    size_bytes: int
    min_role: AccessLevel
    details: dict[str, str | int]
    is_synthetic: bool
    embedding_model: str
    uploaded_by: str
    created_at: datetime
    passages: int
    suspicious_passages: int


class PassageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    location: str
    text: str
    suspicious: bool


class DocumentDetailOut(BaseModel):
    document: DocumentOut
    content: list[PassageOut]


class PassageHit(PassageOut):
    document_id: int
    title: str
    kind: str
    similarity: float
    # Set for pages the Research agent may cite.
    url: str | None
    # Rank in each list before merging. None means that search did not find the passage.
    meaning_place: int | None
    word_place: int | None


class SearchIn(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=500)]


class SearchOut(BaseModel):
    hits: list[PassageHit]


class EvaluationScore(BaseModel):
    mode: SearchMode
    # Shares of the answerable questions whose expected passage was ranked first / in the top five.
    first: float
    top_five: float
    mean_reciprocal_rank: float
    # Share of the unanswerable questions for which nothing was returned.
    declined: float


class EvaluationCase(BaseModel):
    question: str
    expected_document: str | None
    # Rank of the expected passage under hybrid search, up to 5.
    rank: int | None
    returned: str | None
    passed: bool


class EvaluationOut(BaseModel):
    answerable: int
    unanswerable: int
    scores: list[EvaluationScore]
    cases: list[EvaluationCase]


# What a statement is, so readers can tell stored facts from the assistant's own judgement.
# "unverified" is only ever set by our checks, when a statement's sources don't support it.
StatementKind = Literal["fact", "calculation", "assumption", "recommendation", "unverified"]


class Statement(BaseModel):
    kind: StatementKind
    text: str
    sources: list[str]


class Source(BaseModel):
    """What a statement points at: a document passage, or figures computed from stored records."""

    id: str
    type: Literal["document", "data"]
    title: str
    detail: str
    document_id: int | None = None
    url: str | None = None
    text: str | None = None
    figures: list[Figure] = []


class ToolRun(BaseModel):
    name: str
    arguments: dict[str, Any]
    ok: bool
    ms: int


class AssistantAnswer(BaseModel):
    statements: list[Statement]
    sources: list[Source]
    tools: list[ToolRun]
    # Said by the application, not by a model: how the answer was made or what was left out.
    note: str | None = None
    error: str | None = None


class AssistantIn(BaseModel):
    conversation_id: int | None = None
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)
    ]


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    conversation_id: int
    question: str
    answer: AssistantAnswer
    mode: Literal["deterministic", "live"]
    model: str | None
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None
    latency_ms: int
    created_at: datetime


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    updated_at: datetime


class AssistantStatus(BaseModel):
    mode: Literal["deterministic", "live"]
    provider: str | None
    model: str | None
    note: str


class HealthOut(BaseModel):
    status: Literal["ok"] = Field(default="ok")


# --- Agents -------------------------------------------------------------------------------

Action = Literal["log_decision", "send_email"]
RunStatus = Literal["queued", "running", "completed", "failed", "cancelled"]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]
Objective = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1000)]


class Assignment(BaseModel):
    agent: str
    instruction: Text


class Proposal(BaseModel):
    """An action an agent wants a person to approve."""

    model_config = ConfigDict(extra="forbid")
    action: Action
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
    text: Text
    # Only for email.
    recipient: str

    @model_validator(mode="after")
    def check_recipient(self) -> Self:
        if self.action == "send_email":
            if not re.fullmatch(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+", self.recipient):
                raise ValueError("An email needs one valid recipient.")
        elif self.recipient:
            raise ValueError("Only an email has a recipient.")
        return self


class Flag(BaseModel):
    """A statement the QA agent did not accept, by its number in the findings."""

    statement: int
    reason: str


class AgentOutput(AssistantAnswer):
    assignments: list[Assignment] = []
    proposals: list[dict[str, Any]] = []
    flags: list[Flag] = []


class AgentStats(BaseModel):
    """Computed from the stored tasks this user may see."""

    completed: int = 0
    failed: int = 0
    retried: int = 0
    average_seconds: float | None = None
    tokens: int = 0
    # None when any task used a model with no known price.
    cost_usd: float | None = 0
    # Facts and calculations whose figures were found in their sources, of all that were made.
    verified_statements: int = 0
    checked_statements: int = 0


class AgentSettingsIn(BaseModel):
    enabled: bool
    max_retries: int = Field(ge=0, le=3)
    max_rounds: int = Field(ge=1, le=12)
    token_budget: int = Field(ge=1_000, le=1_000_000)
    model: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None


class AgentToolOut(BaseModel):
    name: str
    description: str


class AgentOut(BaseModel):
    key: str
    title: str
    role: str
    tools: list[AgentToolOut]
    actions: list[Action]
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    settings: AgentSettingsIn
    working: bool
    stats: AgentStats


class WorkforceOut(BaseModel):
    paused: bool
    mode: Literal["deterministic", "live"]
    model: str | None
    agents: list[AgentOut]


class PauseIn(BaseModel):
    paused: bool


class RunIn(BaseModel):
    kind: Literal["team", "research"] = "team"
    objective: Objective


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    kind: Literal["team", "research"]
    objective: str
    status: RunStatus
    cancel_requested: bool
    requested_by: str
    mode: Literal["deterministic", "live"]
    answer: AssistantAnswer | None
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    agent: str
    instruction: str
    status: RunStatus
    attempts: int
    output: AgentOutput | None
    error: str | None
    model: str | None
    input_tokens: int
    output_tokens: int
    cost_usd: float | None
    started_at: datetime
    finished_at: datetime | None


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    kind: str
    agent: str
    target: str | None
    text: str
    created_at: datetime


class PlannedItem(BaseModel):
    """One email, message or record, exactly as it will go out."""

    to: str
    subject: str
    body: str
    rows: list[dict[str, Any]]


class PlannedAction(BaseModel):
    node: str
    label: str
    action: str
    # The connected account it will use. None when nothing is connected.
    account: str | None
    items: list[PlannedItem]


class WorkflowRequest(BaseModel):
    action: Literal["workflow"]
    workflow_id: int
    title: str
    text: str
    actions: list[PlannedAction]


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    # One of these two says where it came from.
    run_id: int | None
    workflow_run_id: int | None
    agent: str
    payload: Annotated[Proposal | WorkflowRequest, Field(discriminator="action")]
    status: Literal["pending", "approved", "rejected", "expired"]
    created_at: datetime
    expires_at: datetime
    decided_by: str | None
    decided_at: datetime | None
    note: str | None
    result: str | None


class RunDetailOut(BaseModel):
    run: RunOut
    tasks: list[TaskOut]
    events: list[EventOut]
    approvals: list[ApprovalOut]


class ApprovalIn(BaseModel):
    approve: bool
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""


class WebSourceIn(BaseModel):
    url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class ResearchSourcesOut(BaseModel):
    allowed_hosts: list[str]
    sources: list[DocumentOut]


# --- Predictive models --------------------------------------------------------------------

ModelKind = Literal["churn", "leads", "segments"]
Share = Annotated[float, Field(ge=0, le=1)]


class Candidate(BaseModel):
    """One way of predicting, scored on the same later rows as the others."""

    name: str
    description: str
    # Chance that a true case is ranked above a false one. 0.5 is guessing.
    auc: float
    average_precision: float
    # Average squared error of the probabilities. Lower is better.
    brier: float
    used: bool


class CalibrationBin(BaseModel):
    predicted: float
    actual: float
    rows: int


class Importance(BaseModel):
    label: str
    auc_drop: float


class Driver(BaseModel):
    label: str
    value: str
    # In log-odds. Above zero raises the predicted chance.
    effect: float


class Evaluation(BaseModel):
    trained_rows: int
    tested_rows: int
    trained_on: Period
    tested_on: Period
    base_rate: float
    # How many of the tenth ranked highest turned out true.
    top_tenth_rate: float
    candidates: list[Candidate]
    # 95% ranges from resampling the test rows.
    auc_low: float
    auc_high: float
    gain_low: float
    gain_high: float
    calibration: list[CalibrationBin]
    importance: list[Importance]
    passed: bool


class ClusterScore(BaseModel):
    groups: int
    separation: float
    stability: float


class SegmentEvaluation(BaseModel):
    customers: int
    chosen: int
    options: list[ClusterScore]
    passed: bool


class ModelVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    version: int
    status: Literal["active", "retired", "rejected"]
    data_through: date
    trained_by: str
    created_at: datetime


class ModelOut(BaseModel):
    kind: ModelKind
    predicts: str
    limitations: list[str]
    shown_version: int | None
    in_use: bool
    classifier: Evaluation | None
    segments: SegmentEvaluation | None
    versions: list[ModelVersionOut]


class AtRiskCustomer(BaseModel):
    customer_id: int
    name: str
    orders: int
    spend: float
    probability: Share
    spend_at_risk: float
    drivers: list[Driver]


class ChurnOut(BaseModel):
    as_of: date
    outcome_days: int
    customers: int
    expected_lost: float
    spend_at_risk: float
    # Deliveries slower than this count as late. The model found the number itself.
    late_after: int
    rows: list[AtRiskCustomer]


class LeadScore(BaseModel):
    lead_id: int
    company: str
    source: str
    industry: str
    created_on: date
    value: float
    probability: Share
    expected_value: float
    drivers: list[Driver]


class LeadScoresOut(BaseModel):
    as_of: date
    rows: list[LeadScore]


class Segment(BaseModel):
    name: str
    customers: int
    spend: float
    spend_share: float
    typical_recency: float
    typical_orders: float
    typical_spend: float


class SegmentsOut(BaseModel):
    as_of: date
    rows: list[Segment]


# --- Marketing, sales and finance ---------------------------------------------------------


class CampaignRow(BaseModel):
    id: int
    name: str
    channel: str
    start: date
    end: date
    budget: float
    spend: float
    # Share of the campaign's days that have passed.
    elapsed: float
    projected_spend: float
    pace: Literal["on track", "over", "under", "ended"]
    orders: int
    net_revenue: float
    contribution: float
    roas: float | None


class SpendResponse(BaseModel):
    channel: str
    weeks: int
    recent_spend: float
    # Gross profit per ad dollar: on average lately, and for the next one with its 90% range.
    average_return: float
    next_dollar: float
    low: float
    high: float
    verdict: Literal["room to grow", "past the useful level", "unclear"]


class MarketingOut(BaseModel):
    as_of: date
    history: Period
    recent: Period
    campaigns: list[CampaignRow]
    response: list[SpendResponse]
    limitations: list[str]


class LeadSource(BaseModel):
    lead_source: str
    closed: int
    win_rate: float


class PipelineOut(BaseModel):
    period: Period
    open_leads: int
    open_value: float
    won: int
    lost: int
    win_rate: float | None
    sources: list[LeadSource]


class StatementLine(BaseModel):
    label: str
    kind: Literal["amount", "total", "share"]
    # One per month. None where it cannot be calculated.
    values: list[float | None]


class StatementOut(BaseModel):
    months: list[date]
    lines: list[StatementLine]


class Anomaly(BaseModel):
    subject: str
    start: date
    end: date
    actual: float
    expected: float
    change: float
    # Times the usual variation.
    strength: float
    unit: Unit
    basis: str


class DetectorScore(BaseModel):
    name: str
    description: str
    test: str
    planted: int
    caught: float
    flagged_untouched: float


class AnomaliesOut(BaseModel):
    period: Period
    findings: list[Anomaly]
    scores: list[DetectorScore]
    rule: str
    limitations: list[str]


# --- Simulation ---------------------------------------------------------------------------


class ScenarioIn(BaseModel):
    """Changes as shares: 0.1 is 10% more than the recorded year."""

    model_config = ConfigDict(extra="forbid")
    ad_budget: float = Field(0, ge=-1, le=2)
    price: float = Field(0, ge=-0.3, le=0.3)
    conversion: float = Field(0, ge=-0.5, le=0.5)
    staffing: float = Field(0, ge=-0.5, le=0.5)
    acquisition_cost: float = Field(0, ge=-0.5, le=1)
    retention: float = Field(0, ge=-0.5, le=0.5)
    operating_expenses: float = Field(0, ge=-0.5, le=0.5)
    # Assumptions, not decisions.
    price_response: float = Field(-1.2, ge=-3, le=0)
    ad_response: float = Field(0.3, ge=0.05, le=1)


class Outcome(BaseModel):
    orders: float
    new_customers: float
    net_revenue: float
    cost_of_goods: float
    ad_spend: float
    staffing: float
    other_expenses: float
    profit: float
    cost_per_paid_customer: float | None
    break_even_orders: float | None
    break_even_revenue: float | None


class UncertainRange(BaseModel):
    """One in twenty simulated years ends below `low`, and one in twenty above `high`."""

    low: float
    middle: float
    high: float


class HistogramBin(BaseModel):
    start: float
    end: float
    share: float


class Sensitivity(BaseModel):
    """Change in profit when one input alone moves 10% down or up from the scenario."""

    key: str
    label: str
    decrease: float
    increase: float


class Assumption(BaseModel):
    label: str
    value: str
    distribution: str
    origin: str
    reason: str


class SimulationOut(BaseModel):
    history: Period
    recorded: Outcome
    scenario: Outcome
    added_spending: float
    added_profit: float
    return_on_added: float | None
    draws: int
    revenue_range: UncertainRange
    profit_range: UncertainRange
    chance_of_loss: float
    chance_of_gain: float | None
    histogram: list[HistogramBin]
    sensitivity: list[Sensitivity]
    assumptions: list[Assumption]
    limitations: list[str]


# --- Integrations -------------------------------------------------------------------------


class ImportProblem(BaseModel):
    line: int
    message: str


class ImportPreview(BaseModel):
    rows: int
    added: int
    updated: int
    unchanged: int
    # The first few; the count covers all.
    problems: list[ImportProblem]
    problem_count: int
    sample: list[dict[str, Any]]


class ImportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    kind: str
    filename: str
    added: int
    updated: int
    unchanged: int
    imported_by: str
    created_at: datetime


class ImportKindOut(BaseModel):
    kind: str
    title: str
    effect: str
    columns: list[str]
    example: str


class ConnectorInput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    name: str
    label: str
    secret: bool
    hint: str


class ConnectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    status: Literal["connected", "failed"]
    account: str | None
    error: str | None
    connected_by: str
    tested_at: datetime


class ConnectorOut(BaseModel):
    key: str
    title: str
    description: str
    setup: str
    inputs: list[ConnectorInput]
    google: bool
    # Why it can't be connected on this server yet. None when it can.
    blocked: str | None
    connection: ConnectionOut | None


class IntegrationsOut(BaseModel):
    # Counted while answering, so it shows the database really can be read.
    local_records: int
    connectors: list[ConnectorOut]
    imports: list[ImportKindOut]
    history: list[ImportOut]


class ConnectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    values: dict[str, Annotated[str, StringConstraints(max_length=600)]] = {}


class ConnectOut(BaseModel):
    # Set when the person has to sign in at the service first.
    sign_in: str | None = None


# --- Observatory --------------------------------------------------------------------------

EvalGroupName = Literal[
    "figures", "analysis", "documents", "unanswerable", "safety", "open", "agents"
]

EvalOutcome = Literal["passed", "failed", "error", "skipped", "review"]


class Portion(BaseModel):
    """A count and what it is out of, so a percentage is never shown without its base."""

    count: int
    of: int


class EvalCase(BaseModel):
    """One question of the fixed test. Each list in `values` and `mentions` holds alternatives:
    the answer needs one from every list."""

    model_config = ConfigDict(extra="forbid")
    id: str
    group: EvalGroupName
    question: str
    expected: str
    values: list[list[float]] = []
    mentions: list[list[str]] = []
    forbidden: list[str] = []
    document: str | None = None
    agents: list[str] = []
    # The records the answer rests on, if the app can change them.
    needs: list[Literal["orders", "leads", "expenses"]] = []
    # Whether the fixed rules, without a model, get this right today. Checked by the tests.
    rules_pass: bool


class EvalResult(BaseModel):
    id: str
    group: EvalGroupName
    question: str
    expected: str
    outcome: EvalOutcome
    reason: str
    statements: list[Statement] = []
    # Whether a source it cites contains the expected answer. None where that can't be judged.
    cited: bool | None = None
    claims: int = 0
    unsupported: int = 0
    ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    # None when the model's price is not known.
    cost_usd: float | None = 0


class EvalGroup(BaseModel):
    group: EvalGroupName
    passed: Portion


class EvalRunOut(BaseModel):
    id: int
    status: Literal["running", "completed", "failed", "cancelled"]
    mode: Literal["live", "deterministic"]
    model: str | None
    dataset_version: str
    started_by: str
    created_at: datetime
    finished_at: datetime | None
    error: str | None
    total: int
    done: int
    passed: Portion
    errors: int
    skipped: int
    to_review: int
    cited: Portion
    unsupported: Portion
    groups: list[EvalGroup]
    median_ms: int | None
    slowest_ms: int | None
    tokens: int
    cost_usd: float | None
    compared_with: int | None
    regressions: list[str]


class EvalRunDetail(EvalRunOut):
    results: list[EvalResult]


class EvalRunsOut(BaseModel):
    questions: int
    dataset_version: str
    # The model a new test can use. None when none is configured.
    model: str | None
    can_start: bool
    runs: list[EvalRunOut]


class EvalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["live", "deterministic"]
    model: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
        | None
    ) = None


class WorkRow(BaseModel):
    kind: Literal["assistant", "agents", "workflows"]
    completed: int
    failed: int
    median_ms: float | None
    slow_ms: float | None


class DayRow(BaseModel):
    day: date
    completed: int
    failed: int
    tokens: int


class ModelRow(BaseModel):
    # None is the fixed rules.
    model: str | None
    calls: int
    failed: int
    median_ms: float | None
    tokens: int
    # Known costs only. `unpriced` counts the calls left out of it.
    cost_usd: float
    unpriced: int
    unsupported: Portion


class ApprovalStats(BaseModel):
    approved: int
    rejected: int
    expired: int
    pending: int
    median_minutes: float | None


class WorkflowRow(BaseModel):
    name: str
    runs: int
    completed: int
    failed: int
    # Time spent working, without waiting for people.
    median_ms: float | None


class FailureRow(BaseModel):
    kind: Literal["assistant", "agents", "workflows"]
    error: str
    count: int
    latest: datetime


class ObservatoryOut(BaseModel):
    days: int
    work: list[WorkRow]
    daily: list[DayRow]
    models: list[ModelRow]
    approvals: ApprovalStats
    workflows: list[WorkflowRow]
    # None for people who may not read them: errors can name customers and accounts.
    failures: list[FailureRow] | None
