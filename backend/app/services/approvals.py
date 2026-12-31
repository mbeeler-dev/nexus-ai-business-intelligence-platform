"""Decides which proposed actions reach a person, and carries out the approved ones once."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.ai.agents import AGENTS
from app.models import Approval, AuditLog, Decision, Organization, Role, Run, User
from app.schemas import Proposal
from app.security import roles_up_to

LIFETIME = timedelta(hours=72)


class CannotDecide(Exception):
    """The request can't be approved or rejected now. The message is safe to show."""


def policy(db: Session, run: Run, agent: str, raw: dict[str, Any]) -> tuple[Proposal | None, str]:
    """The rules every proposal must pass, whatever a model says about it."""
    try:
        proposal = Proposal.model_validate(raw)
    except ValidationError:
        return None, "The action was incomplete."
    if proposal.action not in AGENTS[agent].proposes:
        return None, f"The {AGENTS[agent].title} agent may not propose this action."
    if Role.ANALYST not in roles_up_to(run.access_role):
        return None, "Runs started by viewers can't request actions."
    waiting = db.scalar(
        select(Approval.id).where(
            Approval.org_id == run.org_id,
            Approval.status == "pending",
            Approval.expires_at > datetime.now(UTC),
            Approval.action == proposal.action,
            Approval.payload == proposal.model_dump(),
        )
    )
    if waiting:
        return None, "The same action is already waiting for approval."
    return proposal, ""


def expire(db: Session, org_id: int) -> None:
    """Mark overdue requests. The caller commits."""
    db.execute(
        update(Approval)
        .where(
            Approval.org_id == org_id,
            Approval.status == "pending",
            Approval.expires_at <= datetime.now(UTC),
        )
        .values(status="expired")
    )


def decide(db: Session, user: User, approval: Approval, approve: bool, note: str) -> None:
    """Record the decision and carry the action out in one transaction. The caller commits."""
    # Locked and read again, so two people clicking at once can't run the action twice.
    db.refresh(approval, with_for_update=True)
    if approval.status == "pending" and approval.expires_at <= datetime.now(UTC):
        raise CannotDecide("This request has expired. Run the agents again to get a new one.")
    if approval.status != "pending":
        raise CannotDecide(f"This request was already {approval.status}.")
    if approve and db.get_one(Organization, user.org_id, with_for_update=True).agents_paused:
        raise CannotDecide("Agents are stopped. Turn them back on before approving actions.")
    approval.status = "approved" if approve else "rejected"
    approval.decided_by = user.name
    approval.decided_at = datetime.now(UTC)
    approval.note = note or None
    if approve:
        approval.result = _carry_out(db, user, approval)
    db.add(
        AuditLog(
            org_id=user.org_id,
            user_id=user.id,
            action=f"approval.{'approve' if approve else 'reject'}",
            detail={"approval_id": approval.id, "action": approval.action, "agent": approval.agent},
        )
    )


def _carry_out(db: Session, user: User, approval: Approval) -> str:
    proposal = Proposal.model_validate(approval.payload)
    if proposal.action == "log_decision":
        db.add(
            Decision(
                org_id=user.org_id,
                title=proposal.title,
                rationale=proposal.text,
                decided_on=date.today(),
                decided_by=user.name,
            )
        )
        return "Added to the decision log."
    # Sending needs an email connection, which arrives with integrations in phase 5.
    return "Approved, but not sent: no email service is connected."
