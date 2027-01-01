"""Decides which proposed actions reach a person, and carries out the approved ones once."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.ai.agents import AGENTS
from app.integrations import service
from app.integrations.connectors import ServiceError, Uncertain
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
    """Mark agents' overdue requests. The workflow clock closes its own, because a run waits on
    them. The caller commits."""
    db.execute(
        update(Approval)
        .where(
            Approval.org_id == org_id,
            Approval.run_id.is_not(None),
            Approval.status == "pending",
            Approval.expires_at <= datetime.now(UTC),
        )
        .values(status="expired")
    )


def _expired(approval: Approval) -> bool:
    return approval.expires_at <= datetime.now(UTC)


def decide(db: Session, user: User, approval: Approval, approve: bool, note: str) -> None:
    """Record the decision, and log an approved decision in the same transaction. The caller
    commits. Only then does anything leave NEXUS: see send_email and the workflow engine."""
    # Locked and read again, so two people clicking at once can't run the action twice.
    db.refresh(approval, with_for_update=True)
    if approval.status == "pending" and _expired(approval):
        raise CannotDecide("This request has expired. Run it again to get a new one.")
    if approval.status != "pending":
        raise CannotDecide(f"This request was already {approval.status}.")
    if approve and db.get_one(Organization, user.org_id, with_for_update=True).agents_paused:
        raise CannotDecide("Automation is stopped. Turn it back on before approving actions.")
    approval.status = "approved" if approve else "rejected"
    approval.decided_by = user.name
    approval.decided_at = datetime.now(UTC)
    approval.note = note or None
    if approve and approval.action == "log_decision":
        _log_decision(db, user, approval)
    db.add(
        AuditLog(
            org_id=user.org_id,
            user_id=user.id,
            action=f"approval.{'approve' if approve else 'reject'}",
            detail={"approval_id": approval.id, "action": approval.action, "agent": approval.agent},
        )
    )


def _log_decision(db: Session, user: User, approval: Approval) -> None:
    proposal = Proposal.model_validate(approval.payload)
    db.add(
        Decision(
            org_id=user.org_id,
            title=proposal.title,
            rationale=proposal.text,
            decided_on=date.today(),
            decided_by=user.name,
        )
    )
    approval.result = "Added to the decision log."


def send_email(db: Session, approval: Approval) -> None:
    """Send an email an agent proposed, once its approval is saved. A crash in between means it
    is not sent, never that it is sent twice."""
    proposal = Proposal.model_validate(approval.payload)
    # shortcut: agents' emails go from whichever mailbox is connected now. Store the mailbox with
    # the request, as workflows do, if a company ever switches between several.
    mailbox = service.destination(service.find(db, approval.org_id, "gmail"))
    approval.result = "Sending started, but its end was not recorded. Check the mailbox."
    db.commit()
    item = {"to": proposal.recipient, "subject": proposal.title, "body": proposal.text}
    try:
        approval.result = service.send(
            approval.org_id, "gmail", mailbox, item, f"nexus-{approval.id}"
        )
    except Uncertain as error:
        approval.result = f"It may have been sent. Check the mailbox. {error}"
    except ServiceError as error:
        approval.result = f"Approved, but not sent: {error}"
    db.commit()
