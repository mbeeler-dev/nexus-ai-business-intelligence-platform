from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select, update

from app.ai import evals
from app.ai.providers import get_provider
from app.api.assistant import provider_for
from app.api.deps import DB, Admin, Viewer
from app.models import AuditLog, Evaluation, Organization, Role
from app.schemas import EvalIn, EvalRunDetail, EvalRunsOut, ObservatoryOut
from app.security import roles_up_to, throttle
from app.services.observatory import observe

router = APIRouter(prefix="/observatory", tags=["observatory"])


@router.get("")
def overview(
    user: Viewer, db: DB, days: Annotated[int, Query(ge=1, le=365)] = 30
) -> ObservatoryOut:
    """Totals for the whole workspace. They never include questions, answers or names."""
    may_read_errors = Role.ANALYST in roles_up_to(user.role)
    return observe(db, user.org_id, days, with_errors=may_read_errors)


@router.get("/evaluations")
def list_evaluations(user: Viewer, db: DB) -> EvalRunsOut:
    provider = provider_for(user)
    synthetic = db.get_one(Organization, user.org_id).is_synthetic
    return EvalRunsOut(
        questions=len(evals.CASES),
        dataset_version=evals.VERSION,
        model=provider.model if provider else None,
        can_start=synthetic and Role.ADMIN in roles_up_to(user.role),
        runs=evals.history(db, user.org_id),
    )


def _evaluation(db: DB, user: Viewer, evaluation_id: int) -> Evaluation:
    found = db.scalar(
        select(Evaluation).where(Evaluation.org_id == user.org_id, Evaluation.id == evaluation_id)
    )
    if found is None:
        raise HTTPException(404, "Test not found.")
    return found


@router.get("/evaluations/{evaluation_id}")
def read_evaluation(evaluation_id: int, user: Viewer, db: DB) -> EvalRunDetail:
    """Every question with its answer. The test asks with a visitor's access, so anyone may read."""
    found = _evaluation(db, user, evaluation_id)
    return evals.describe(found, evals.previous(db, found))


@router.post("/evaluations", status_code=202)
def start_evaluation(body: EvalIn, user: Admin, db: DB) -> dict[str, int]:
    throttle(f"evaluate:{user.org_id}", "Wait a few minutes before the next test.", limit=10)
    provider = get_provider(body.model) if body.mode == "live" else None
    if body.mode == "live" and provider is None:
        raise HTTPException(409, "No AI model is configured.")
    try:
        evaluation = evals.start(db, user.org_id, provider, user.name)
    except evals.CannotEvaluate as error:
        raise HTTPException(409, str(error)) from error
    db.add(
        AuditLog(
            org_id=user.org_id,
            user_id=user.id,
            action="evaluation.start",
            detail={"evaluation_id": evaluation.id, "model": evaluation.model},
        )
    )
    db.commit()
    evals.submit(user.org_id, evaluation.id, provider)
    return {"id": evaluation.id}


@router.post("/evaluations/{evaluation_id}/cancel", status_code=204)
def cancel_evaluation(evaluation_id: int, user: Admin, db: DB) -> None:
    """It stops after the question it is on."""
    found = _evaluation(db, user, evaluation_id)
    db.execute(
        update(Evaluation)
        .where(Evaluation.org_id == user.org_id, Evaluation.id == found.id)
        .where(Evaluation.status == "running")
        .values(status="cancelled", error="It was cancelled.", finished_at=func.now())
    )
    db.commit()
