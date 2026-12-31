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
    detail: dict[str, str | int]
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


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    run_id: int
    agent: str
    action: Action
    payload: Proposal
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
