"""Predictive models, marketing, sales, finance and scenarios."""

from datetime import date

from fastapi import APIRouter

from app.api.deps import DB, Analyst, Viewer
from app.schemas import (
    AnomaliesOut,
    ChurnOut,
    LeadScoresOut,
    MarketingOut,
    ModelKind,
    ModelOut,
    PipelineOut,
    ScenarioIn,
    SegmentsOut,
    SimulationOut,
    StatementOut,
)
from app.security import throttle
from app.services import anomalies as anomaly_service
from app.services import marketing as marketing_service
from app.services import metrics, operations, predictions, simulation

router = APIRouter(tags=["intelligence"])


@router.get("/models/{kind}")
def model(kind: ModelKind, user: Viewer, db: DB) -> ModelOut:
    """How a model was tested against simple rules, its limits and every version."""
    return predictions.describe(db, user.org_id, kind)


@router.post("/models/{kind}/train", status_code=201)
def train(kind: ModelKind, user: Analyst, db: DB) -> ModelOut:
    """Train a new version on the latest data. It is put to use only if it passes its test."""
    throttle(f"train:{user.org_id}", "Models can be trained 10 times in five minutes.", 10)
    predictions.train(db, user.org_id, kind, user)
    return predictions.describe(db, user.org_id, kind)


@router.get("/sales/pipeline")
def pipeline(
    user: Viewer, db: DB, start: date | None = None, end: date | None = None
) -> PipelineOut:
    period = metrics.resolve_period(metrics.history(db, user.org_id), start, end)
    totals, sources = operations.pipeline(db, user.org_id, period)
    return PipelineOut(period=period, sources=sources, **totals)


@router.get("/sales/leads")
def leads(user: Viewer, db: DB) -> LeadScoresOut:
    return predictions.lead_scores(db, user.org_id)


@router.get("/customers/churn")
def churn(user: Viewer, db: DB) -> ChurnOut:
    return predictions.churn(db, user.org_id)


@router.get("/customers/segments")
def segments(user: Viewer, db: DB) -> SegmentsOut:
    return predictions.segments(db, user.org_id)


@router.get("/marketing")
def marketing(user: Viewer, db: DB, end: date | None = None) -> MarketingOut:
    return marketing_service.marketing(db, user.org_id, end)


@router.get("/finance/statement")
def statement(user: Viewer, db: DB) -> StatementOut:
    return operations.statement(db, user.org_id)


@router.get("/finance/anomalies")
def anomalies(user: Viewer, db: DB) -> AnomaliesOut:
    return anomaly_service.anomalies(db, user.org_id)


@router.post("/simulation")
def simulate(body: ScenarioIn, user: Viewer, db: DB) -> SimulationOut:
    """Projects a scenario from the recorded year. Reads data and changes nothing."""
    return simulation.simulate(db, user.org_id, body)
