"""API contracts. frontend/src/lib/types.ts mirrors this file."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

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


class HealthOut(BaseModel):
    status: Literal["ok"] = Field(default="ok")
