from collections.abc import Sequence
from datetime import date

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select

from app.api.deps import DB, Admin, Analyst, Viewer
from app.models import AuditLog, Decision, Organization
from app.schemas import (
    AuditEntry,
    DataProfileOut,
    DecisionIn,
    DecisionOut,
    Period,
    TableCount,
)
from app.seed.load import BUSINESS_TABLES
from app.services import metrics

router = APIRouter(tags=["organization"])


@router.get("/decisions", response_model=list[DecisionOut])
def list_decisions(user: Viewer, db: DB) -> Sequence[Decision]:
    return db.scalars(
        select(Decision)
        .where(Decision.org_id == user.org_id)
        .order_by(Decision.decided_on.desc(), Decision.id.desc())
        .limit(20)
    ).all()


@router.post("/decisions", status_code=201, response_model=DecisionOut)
def create_decision(body: DecisionIn, user: Analyst, db: DB) -> Decision:
    if body.decided_on > date.today():
        raise HTTPException(422, "The decision date is in the future.")
    decision = Decision(org_id=user.org_id, decided_by=user.name, **body.model_dump())
    db.add(decision)
    db.flush()
    db.add(
        AuditLog(
            org_id=user.org_id,
            user_id=user.id,
            action="decision.create",
            detail={"decision_id": decision.id},
        )
    )
    db.commit()
    return decision


@router.get("/organization/data")
def data_profile(user: Viewer, db: DB) -> DataProfileOut:
    """What is stored for this organization, and whether it is synthetic."""
    try:
        span: Period | None = metrics.history(db, user.org_id)
    except metrics.NoBusinessData:
        span = None
    counts = [
        TableCount(
            table=model.__tablename__,
            rows=db.scalar(
                select(func.count()).select_from(model).where(model.org_id == user.org_id)
            )
            or 0,
        )
        for model in BUSINESS_TABLES
    ]
    organization = db.get_one(Organization, user.org_id)
    return DataProfileOut(history=span, is_synthetic=organization.is_synthetic, tables=counts)


@router.get("/organization/audit", response_model=list[AuditEntry])
def audit_log(user: Admin, db: DB) -> Sequence[AuditLog]:
    return db.scalars(
        select(AuditLog)
        .where(AuditLog.org_id == user.org_id)
        .order_by(AuditLog.id.desc())
        .limit(50)
    ).all()
