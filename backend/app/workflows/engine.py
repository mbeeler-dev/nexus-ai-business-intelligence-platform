"""Runs workflows. PostgreSQL is the queue and the memory: every step is written down before and
after it happens, so a run can stop anywhere and carry on later without doing anything twice."""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import structlog
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.ai import workforce
from app.ai.providers import AIError, Usage, get_provider
from app.db import SessionLocal, org_session
from app.integrations import service
from app.integrations.connectors import CARRIERS, CONNECTORS, ServiceError, Uncertain
from app.models import (
    Approval,
    AuditLog,
    Decision,
    Notification,
    Organization,
    Role,
    Run,
    User,
    Workflow,
    WorkflowRun,
    WorkflowStep,
)
from app.security import roles_up_to
from app.services.forecast import NotEnoughHistory
from app.services.metrics import EmptyRange, NoBusinessData
from app.services.predictions import NotTrained
from app.workflows import steps
from app.workflows.graph import (
    AI,
    ActionNode,
    AnyNode,
    ApprovalNode,
    Condition,
    Data,
    Graph,
    Notify,
    Transform,
    Trigger,
    problems,
)
from app.workflows.sources import SOURCES, Ask
from app.workflows.steps import Content, StepFailed

log = structlog.get_logger()
RETRY_SECONDS = 2.0
TICK_SECONDS = 20.0
MAX_ACTIVE = 10
# A step that keeps taking the server down with it is given up on.
MAX_STARTS = 3
STOPPED = "Automation is stopped. An administrator can turn it back on."
AUTOMATIC = ("schedule", "webhook", "import")

# shortcut: one process at a time, as for the agents. Give each run a lease that expires before
# starting more API processes, or a second one would pick up the first one's running work.
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="workflow")
_shutting_down = threading.Event()
_ticker: threading.Thread | None = None


class CannotStart(Exception):
    """The run can't start now. The message is safe to show."""


class _Interrupted(Exception):
    """The server is going down. The run carries on when it is back."""


class _Cancelled(Exception):
    pass


# --- Starting ------------------------------------------------------------------------------


def start(
    db: Session,
    workflow: Workflow,
    *,
    trigger: str,
    key: str,
    owner_key: str,
    requested_by: str,
    role: str,
    live: bool,
    given: dict[str, Any] | None = None,
) -> tuple[WorkflowRun, bool]:
    """Queue a run, once per key. The caller commits, then submits it if it is new."""
    # Locked, so that two requests can't both take the last free place.
    organization = db.get_one(Organization, workflow.org_id, with_for_update=True)
    known = (
        WorkflowRun.org_id == workflow.org_id,
        WorkflowRun.workflow_id == workflow.id,
        WorkflowRun.idempotency_key == key,
    )
    if existing := db.scalar(select(WorkflowRun).where(*known)):
        return existing, False
    if organization.agents_paused:
        raise CannotStart(STOPPED)
    if found := problems(Graph.model_validate(workflow.graph)):
        raise CannotStart(f"This workflow is not finished: {found[0].message}")
    active = select(func.count()).where(
        WorkflowRun.org_id == workflow.org_id, WorkflowRun.status.in_(("queued", "running"))
    )
    if (db.scalar(active) or 0) >= MAX_ACTIVE:
        raise CannotStart("Other runs are still in progress. Try again when one finishes.")
    run = WorkflowRun(
        org_id=workflow.org_id,
        workflow_id=workflow.id,
        graph=workflow.graph,
        version=workflow.version,
        trigger=trigger,
        idempotency_key=key,
        input=given or {},
        status="queued",
        owner_key=owner_key,
        requested_by=requested_by,
        access_role=role,
        mode="live" if live else "deterministic",
        minutes_saved=workflow.minutes_saved,
    )
    db.add(run)
    db.flush()
    return run, True


def start_automatic(
    db: Session, workflow: Workflow, trigger: str, key: str, given: dict[str, Any] | None = None
) -> tuple[WorkflowRun, bool]:
    """A run nobody clicked for. It has the current rights of the person who saved the workflow."""
    owner = db.get_one(User, workflow.owner_id)
    if not owner.is_active or Role.ANALYST not in roles_up_to(owner.role):
        workflow.enabled, workflow.next_run_at = False, None
        raise CannotStart("The person who set up this workflow may no longer run it.")
    return start(
        db,
        workflow,
        trigger=trigger,
        key=key,
        owner_key=f"user:{owner.id}",
        requested_by=f"{owner.name}, automatically",
        role=owner.role,
        live=get_provider() is not None,
        given=given,
    )


def schedule_next(workflow: Workflow, now: datetime) -> None:
    trigger = Graph.model_validate(workflow.graph).trigger()
    due = workflow.enabled and trigger is not None and trigger.on == "schedule"
    workflow.next_run_at = trigger.schedule.after(now) if due and trigger else None


# --- Carrying out --------------------------------------------------------------------------


class Execution:
    """One stretch of work on a run: until it ends, fails or has to wait for a person."""

    def __init__(self, run_id: int) -> None:
        with SessionLocal() as db:
            self.run = db.get_one(WorkflowRun, run_id)
        self.graph = Graph.model_validate(self.run.graph)
        self.nodes: dict[str, AnyNode] = {n.id: n for n in self.graph.nodes}
        self.usage = Usage()
        self.model: str | None = None
        # The approvals that were open when it had nothing else to do.
        self.waiting: set[str] = set()

    def steps(self) -> dict[str, WorkflowStep]:
        with org_session(self.run.org_id) as db:
            rows = db.scalars(
                select(WorkflowStep).where(
                    WorkflowStep.org_id == self.run.org_id, WorkflowStep.run_id == self.run.id
                )
            )
            return {row.node: row for row in rows}

    def check_stop(self) -> None:
        if _shutting_down.is_set():
            raise _Interrupted
        with org_session(self.run.org_id) as db:
            cancelled, paused = db.execute(
                select(WorkflowRun.cancel_requested, Organization.agents_paused)
                .join(Organization, Organization.id == WorkflowRun.org_id)
                .where(WorkflowRun.id == self.run.id)
            ).one()
        if paused:
            raise _Cancelled("The emergency stop was used.")
        if cancelled:
            raise _Cancelled("The run was cancelled.")

    def record(self, node: str, **values: Any) -> None:
        with org_session(self.run.org_id) as db:
            db.execute(
                update(WorkflowStep)
                .where(
                    WorkflowStep.org_id == self.run.org_id,
                    WorkflowStep.run_id == self.run.id,
                    WorkflowStep.node == node,
                )
                .values(**values)
            )
            db.commit()

    def go(self) -> str:
        """Do every step that is ready, one after another. Returns the run's new status."""
        while True:
            self.check_stop()
            done = self.steps()
            node, taken = self._next(done)
            if node is None:
                self.waiting = {key for key, s in done.items() if s.status == "waiting"}
                return "waiting" if self.waiting else "completed"
            if not taken:
                self._skip(node, "Not on the path this run took.")
                continue
            self._do(node, self._input(node, taken, done))

    def _next(self, done: dict[str, WorkflowStep]) -> tuple[AnyNode | None, list[str]]:
        """A step whose earlier steps have all ended, and which of them lead to it."""
        for node in self.graph.nodes:
            if node.id in done and done[node.id].status != "running":
                continue
            incoming = self.graph.into(node.id)
            ended = [done.get(e.source) for e in incoming]
            if any(s is None or s.status in ("running", "waiting") for s in ended):
                continue
            taken = [
                e.source
                for e, s in zip(incoming, ended, strict=True)
                if s is not None and s.status != "skipped" and s.branch == e.branch
            ]
            return node, taken or ([node.id] if isinstance(node, Trigger) else [])
        return None, []

    def _input(self, node: AnyNode, taken: list[str], done: dict[str, WorkflowStep]) -> Content:
        if isinstance(node, Trigger):
            return Content(self.run.input.get("rows", []))
        contents = []
        for source in dict.fromkeys(taken):
            step = done[source]
            text = step.output.get("text", "")
            contents.append((step.output.get("rows", []), step.error or text))
        return Content(
            [row for rows, _ in contents for row in rows][: steps.MAX_ROWS],
            "\n\n".join(text for _, text in contents if text),
        )

    def _skip(self, node: AnyNode, why: str) -> None:
        with org_session(self.run.org_id) as db:
            db.add(
                WorkflowStep(
                    org_id=self.run.org_id,
                    run_id=self.run.id,
                    node=node.id,
                    status="skipped",
                    attempts=0,
                    output={"note": why},
                    finished_at=datetime.now(UTC),
                )
            )
            db.commit()

    def _do(self, node: AnyNode, content: Content) -> None:
        with org_session(self.run.org_id) as db:
            # Written before anything happens, so a crash leaves a trace of where it was.
            starts = db.scalar(
                insert(WorkflowStep)
                .values(
                    org_id=self.run.org_id,
                    run_id=self.run.id,
                    node=node.id,
                    status="running",
                    attempts=1,
                    output={},
                )
                .on_conflict_do_update(
                    index_elements=["org_id", "run_id", "node"],
                    set_={"attempts": WorkflowStep.attempts + 1},
                )
                .returning(WorkflowStep.attempts)
            )
            db.commit()
        if (starts or 0) > MAX_STARTS + getattr(node, "retries", 0):
            self._fail(node, content, "The server stopped every time this step ran.")
            return
        self.usage, self.model = Usage(), None
        # An action is never repeated on its own: whoever retries it sees what already went out.
        for attempt in range(getattr(node, "retries", 0) + 1):
            try:
                self._work(node, content)
                return
            except (_Interrupted, _Cancelled):
                raise
            except workforce.Stopped as error:
                self.check_stop()
                raise _Cancelled(str(error)) from error
            except (StepFailed, EmptyRange, NotTrained, NotEnoughHistory) as error:
                # Trying again would give the same answer.
                failure = str(error)
                break
            except NoBusinessData:
                failure = "There are no orders to calculate from."
                break
            except (AIError, ServiceError) as error:
                failure = str(error)
                if attempt == getattr(node, "retries", 0):
                    break
                with org_session(self.run.org_id) as db:
                    db.execute(
                        update(WorkflowStep)
                        .where(
                            WorkflowStep.run_id == self.run.id,
                            WorkflowStep.org_id == self.run.org_id,
                            WorkflowStep.node == node.id,
                        )
                        .values(attempts=WorkflowStep.attempts + 1)
                    )
                    db.commit()
                _shutting_down.wait(RETRY_SECONDS * (attempt + 1))
                self.check_stop()
            except Exception:
                log.exception("workflow_step_failed", run_id=self.run.id, node=node.id)
                failure = f"Something went wrong inside this step. Reference: run {self.run.id}."
                break
        self._fail(node, content, failure)

    def _finish(self, node: AnyNode, content: Content, branch: str = "next", **more: Any) -> None:
        self.record(
            node.id,
            status="completed",
            branch=branch,
            output={
                "rows": content.rows[: steps.MAX_ROWS],
                "text": content.text,
                "note": content.note,
                **more,
            },
            error=None,
            finished_at=datetime.now(UTC),
            **self._spent(),
        )

    def _spent(self) -> dict[str, Any]:
        cost = self.usage.cost_usd
        return {
            "model": self.model,
            "input_tokens": self.usage.input_tokens,
            "output_tokens": self.usage.output_tokens,
            "cost_usd": None if cost is None else Decimal(str(cost)),
        }

    def _fail(self, node: AnyNode, content: Content, why: str) -> None:
        handled = any(e.source == node.id and e.branch == "error" for e in self.graph.edges)
        kept = self.steps()[node.id].output.get("deliveries")
        self.record(
            node.id,
            status="failed",
            branch="error",
            error=why,
            output={"rows": content.rows, **({"deliveries": kept} if kept else {})},
            finished_at=datetime.now(UTC),
            **self._spent(),
        )
        if not handled:
            raise StepFailed(f"{node.label}: {why}")

    def _work(self, node: AnyNode, content: Content) -> None:
        match node:
            case Trigger():
                self._finish(node, content)
            case Data():
                rows = SOURCES[node.source].load(
                    Ask(
                        self.run.org_id,
                        self.run.access_role,
                        node.days,
                        node.limit,
                        self.run.input,
                    )
                )
                self._finish(node, Content(rows, content.text, f"Read {len(rows)} rows."))
            case Transform():
                self._finish(node, steps.transform(node, content))
            case Condition():
                answer, note = steps.condition(node, content)
                content.note = note
                self._finish(node, content, "yes" if answer else "no")
            case AI(action="investigate"):
                self._investigate(node, content)
            case AI():
                provider = get_provider() if self.run.mode == "live" else None
                self.model = provider.model if provider else None
                result = steps.AI_STEPS[node.action](node, content, provider, self.usage)
                self._finish(node, result)
            case ApprovalNode():
                self._request(node, content)
            case ActionNode():
                self._act(node, content)
            case Notify():
                self._notify(node, content)

    def _investigate(self, node: AI, content: Content) -> None:
        """Hand the question to the agents. Their run keeps its own full record."""
        with org_session(self.run.org_id) as db:
            run = Run(
                org_id=self.run.org_id,
                kind="team",
                objective=node.instructions,
                status="queued",
                owner_key=self.run.owner_key,
                requested_by=self.run.requested_by,
                access_role=self.run.access_role,
                mode=self.run.mode,
            )
            db.add(run)
            db.commit()
        self.record(node.id, output={"agent_run_id": run.id})
        workforce.execute(run.id)
        with org_session(self.run.org_id) as db:
            run = db.get_one(Run, run.id)
        if run.status == "cancelled":
            raise workforce.Stopped(run.error or "The agents were stopped.")
        if run.status != "completed" or run.answer is None:
            raise AIError(run.error or "The agents could not finish.")
        lines = []
        for statement in run.answer["statements"]:
            doubt = " (not verified)" if statement["kind"] == "unverified" else ""
            lines.append(f"- {statement['text']}{doubt}")
        how = "written by AI" if self.run.mode == "live" else "put together by fixed rules"
        note = f"Agent run {run.id}, {how}. Every figure was checked against its source."
        self._finish(node, Content(content.rows, "\n".join(lines), note), agent_run_id=run.id)

    def _notify(self, node: Notify, content: Content) -> None:
        title = " ".join(steps.fill(node.subject, content).split())[:200]
        text = steps.fill(node.body, content)[:10_000]
        with org_session(self.run.org_id) as db:
            # In one transaction with the step, so a crash can't show it twice.
            db.add(
                Notification(
                    org_id=self.run.org_id, workflow_run_id=self.run.id, title=title, text=text
                )
            )
            db.execute(
                update(WorkflowStep)
                .where(
                    WorkflowStep.org_id == self.run.org_id,
                    WorkflowStep.run_id == self.run.id,
                    WorkflowStep.node == node.id,
                )
                .values(
                    status="completed",
                    branch="next",
                    output={"rows": content.rows, "text": content.text, "note": title},
                    finished_at=datetime.now(UTC),
                )
            )
            db.commit()

    # --- Approvals and actions ---------------------------------------------------------

    def _request(self, node: ApprovalNode, content: Content) -> None:
        """Write down exactly what would happen, and wait for a person."""
        if Role.ANALYST not in roles_up_to(self.run.access_role):
            self.record(
                node.id,
                status="skipped",
                branch=None,
                output={
                    "rows": content.rows,
                    "text": content.text,
                    "note": "The run ends here: a viewer's run can't ask for actions.",
                },
                finished_at=datetime.now(UTC),
            )
            return
        done = self.steps()
        actions = []
        for edge in self.graph.edges:
            target = self.nodes[edge.target]
            if edge.source != node.id or edge.branch != "yes" or target.id in done:
                continue
            if isinstance(target, ActionNode):
                actions.append(
                    {
                        "node": target.id,
                        "label": target.label,
                        "action": target.action,
                        "account": (goes_to := self._destination(target)) and goes_to["account"],
                        "destination": goes_to,
                        "items": steps.deliveries(target, content),
                    }
                )
        if actions and not any(a["items"] for a in actions):
            content.note = "Nothing to approve: no rows reached this step."
            self._finish(node, content, "no")
            return
        payload = {
            "action": "workflow",
            "workflow_id": self.run.workflow_id,
            "title": node.label,
            "text": steps.fill(node.message, content),
            "actions": actions,
        }
        with org_session(self.run.org_id) as db:
            approval = Approval(
                org_id=self.run.org_id,
                workflow_run_id=self.run.id,
                agent=node.id,
                action="workflow",
                payload=payload,
                expires_at=datetime.now(UTC) + timedelta(hours=node.expires_hours),
            )
            db.add(approval)
            db.flush()
            db.execute(
                update(WorkflowStep)
                .where(
                    WorkflowStep.org_id == self.run.org_id,
                    WorkflowStep.run_id == self.run.id,
                    WorkflowStep.node == node.id,
                )
                .values(
                    status="waiting",
                    output={
                        "rows": content.rows,
                        "text": content.text,
                        "approval_id": approval.id,
                        "note": "Waiting for a person to decide.",
                    },
                )
            )
            db.commit()

    def _destination(self, node: ActionNode) -> dict[str, Any] | None:
        if node.action not in CARRIERS:
            return None
        with org_session(self.run.org_id) as db:
            return service.destination(service.find(db, self.run.org_id, CARRIERS[node.action]))

    def _approved(self, node: ActionNode) -> tuple[Approval, dict[str, Any]]:
        """The approval this action rests on. Checked here too, whatever the graph says."""
        gate = self.graph.into(node.id)[0].source
        with org_session(self.run.org_id) as db:
            approval = db.scalar(
                select(Approval)
                .where(
                    Approval.org_id == self.run.org_id,
                    Approval.workflow_run_id == self.run.id,
                    Approval.agent == gate,
                )
                .order_by(Approval.id.desc())
                .limit(1)
            )
        if approval is None or approval.status != "approved":
            raise StepFailed("Nobody approved this action.")
        if approval.expires_at <= datetime.now(UTC):
            raise StepFailed("The approval ran out before this was done.")
        found = next((a for a in approval.payload["actions"] if a["node"] == node.id), None)
        if found is None:
            raise StepFailed("This action was not part of what was approved.")
        return approval, found

    def _act(self, node: ActionNode, content: Content) -> None:
        """Do what was approved, item by item. Each is marked before it leaves and after, so
        nothing is ever sent twice: an item with an unclear end is left for a person to check."""
        approval, approved = self._approved(node)
        kept = self.steps()[node.id].output.get("deliveries")
        items: list[dict[str, Any]] = kept or [
            {"to": i["to"], "status": "pending", "result": None} for i in approved["items"]
        ]

        def save() -> None:
            self.record(node.id, output={"rows": content.rows, "deliveries": items})

        for number, (item, planned) in enumerate(zip(items, approved["items"], strict=True)):
            if item["status"] == "sending":
                item |= {"status": "unclear", "result": "The server stopped while this was sent."}
            if item["status"] in ("done", "unclear"):
                continue
            save()
            self.check_stop()
            item |= {"status": "sending", "result": None}
            save()
            try:
                item["result"] = self._deliver(
                    approval, approved, planned, f"nexus-{approval.id}-{node.id}-{number}"
                )
                item["status"] = "done"
            except Uncertain as error:
                item |= {"status": "unclear", "result": str(error)}
            except ServiceError as error:
                item |= {"status": "not sent", "result": str(error)}
            save()
        unclear = [i for i in items if i["status"] == "unclear"]
        missed = [i for i in items if i["status"] == "not sent"]
        if missed or unclear:
            parts = [f"{sum(i['status'] == 'done' for i in items)} of {len(items)} done."]
            if missed:
                parts.append(f"{len(missed)} not sent: {missed[0]['result']}")
            if unclear:
                parts.append(
                    f"{len(unclear)} may have gone out. Check at the service; "
                    "NEXUS will not send them again."
                )
            raise StepFailed(" ".join(parts))
        self._finish(node, Content(content.rows, content.text, f"Done: {len(items)}."),
                     deliveries=items)  # fmt: skip

    def _deliver(
        self, approval: Approval, approved: dict[str, Any], item: dict[str, Any], key: str
    ) -> str:
        if approved["action"] == "log_decision":
            with org_session(self.run.org_id) as db:
                db.add(
                    Decision(
                        org_id=self.run.org_id,
                        title=item["subject"],
                        rationale=item["body"],
                        decided_on=datetime.now(UTC).date(),
                        decided_by=approval.decided_by,
                    )
                )
                db.commit()
            return "Added to the decision log."
        provider = CARRIERS[approved["action"]]
        result = service.send(self.run.org_id, provider, approved["destination"], item, key)
        with org_session(self.run.org_id) as db:
            db.add(
                AuditLog(
                    org_id=self.run.org_id,
                    action=f"integration.{approved['action']}",
                    detail={
                        "workflow_run_id": self.run.id,
                        "approval_id": approval.id,
                        "service": CONNECTORS[provider].title,
                        "to": item["to"],
                    },
                )
            )
            db.commit()
        return result


def execute(run_id: int) -> None:
    """Work on a queued run until it ends or has to wait, and record how it stands."""
    with SessionLocal() as db:
        # Only one worker can take it, and only while it is queued.
        claimed = db.scalar(
            update(WorkflowRun)
            .where(WorkflowRun.id == run_id, WorkflowRun.status == "queued")
            .values(status="running", error=None)
            .returning(WorkflowRun.id)
        )
        db.commit()
    if claimed is None:
        return
    status, error, waiting = "failed", None, set[str]()
    try:
        execution = Execution(run_id)
        status = execution.go()
        waiting = execution.waiting
    except _Interrupted:
        status = "queued"
    except _Cancelled as stop:
        status, error = "cancelled", str(stop)
    except StepFailed as failure:
        error = str(failure)
    except Exception:
        log.exception("workflow_run_failed", run_id=run_id)
        error = f"Something went wrong on the server. Reference: run {run_id}."
    with SessionLocal() as db:
        _end(db, run_id, status, error)
        again = status == "waiting" and _decided_meanwhile(db, run_id, waiting)
        db.commit()
    if again:
        execute(run_id)


def _decided_meanwhile(db: Session, run_id: int, waiting: set[str]) -> bool:
    """Someone may have decided between the last look and now. Nobody else would resume the run."""
    open_now = db.scalars(
        select(WorkflowStep.node).where(
            WorkflowStep.run_id == run_id, WorkflowStep.status == "waiting"
        )
    ).all()
    if waiting <= set(open_now):
        return False
    db.execute(update(WorkflowRun).where(WorkflowRun.id == run_id).values(status="queued"))
    return True


def _end(db: Session, run_id: int, status: str, error: str | None) -> None:
    ended = status in ("completed", "failed", "cancelled")
    run = db.scalars(
        update(WorkflowRun)
        .where(WorkflowRun.id == run_id)
        .values(status=status, error=error, finished_at=datetime.now(UTC) if ended else None)
        .returning(WorkflowRun)
    ).one()
    if status == "cancelled":
        withdraw(db, run)
    if status == "failed" and run.trigger in AUTOMATIC:
        name = db.get_one(Workflow, run.workflow_id).name
        db.add(
            Notification(
                org_id=run.org_id,
                workflow_run_id=run.id,
                title=f"“{name}” failed"[:200],
                text=error or "",
            )
        )


def withdraw(db: Session, run: WorkflowRun) -> None:
    """A cancelled run no longer asks for anything, and what it was doing has ended."""
    db.execute(
        update(Approval)
        .where(
            Approval.org_id == run.org_id,
            Approval.workflow_run_id == run.id,
            Approval.status == "pending",
        )
        .values(status="expired", result="The run was cancelled.")
    )
    db.execute(
        update(WorkflowStep)
        .where(
            WorkflowStep.org_id == run.org_id,
            WorkflowStep.run_id == run.id,
            WorkflowStep.status.in_(("running", "waiting")),
        )
        .values(status="failed", error="The run was cancelled.", finished_at=datetime.now(UTC))
    )


def settle(db: Session, approval: Approval) -> int:
    """Move a run on after its approval was given, refused or left to expire. The caller commits,
    then submits the run."""
    run_id = approval.workflow_run_id
    assert run_id is not None
    said = {"approved": "Approved", "rejected": "Rejected"}.get(approval.status, "Expired")
    by = f" by {approval.decided_by}" if approval.decided_by else ""
    step = db.scalar(
        select(WorkflowStep)
        .where(
            WorkflowStep.org_id == approval.org_id,
            WorkflowStep.run_id == run_id,
            WorkflowStep.node == approval.agent,
            WorkflowStep.status == "waiting",
        )
        .with_for_update()
    )
    if step is None:
        return run_id
    step.status = "completed"
    step.branch = "yes" if approval.status == "approved" else "no"
    step.output = {**step.output, "note": f"{said}{by}."}
    step.finished_at = datetime.now(UTC)
    db.execute(
        update(WorkflowRun)
        .where(WorkflowRun.id == run_id, WorkflowRun.status == "waiting")
        .values(status="queued")
    )
    return run_id


def retry(db: Session, run: WorkflowRun) -> None:
    """Queue a failed run again from the step that failed. Finished steps are kept."""
    if db.get_one(Organization, run.org_id).agents_paused:
        raise CannotStart(STOPPED)
    graph = Graph.model_validate(run.graph)
    failed = db.scalars(
        select(WorkflowStep).where(
            WorkflowStep.org_id == run.org_id,
            WorkflowStep.run_id == run.id,
            WorkflowStep.status.in_(("failed", "running")),
        )
    ).all()
    handled = {e.source for e in graph.edges if e.branch == "error"}
    nodes = {n.id: n for n in graph.nodes}
    for step in failed:
        if step.node in handled:
            continue
        items = step.output.get("deliveries", [])
        if any(i["status"] == "unclear" for i in items):
            raise CannotStart(
                "Some actions may already have gone out, so this run can't be retried. Check at "
                "the service, then start a new run for what is missing."
            )
        if any(i["status"] == "done" for i in items):
            still_covered = db.scalar(
                select(Approval.id).where(
                    Approval.org_id == run.org_id,
                    Approval.workflow_run_id == run.id,
                    Approval.agent == graph.into(step.node)[0].source,
                    Approval.status == "approved",
                    Approval.expires_at > datetime.now(UTC),
                )
            )
            if still_covered is None:
                raise CannotStart(
                    "Part of this went out and the approval has run out since. Start a new run "
                    "for the rest."
                )
            # Carries on with the rest, under the approval that already covers it.
            step.status, step.branch, step.finished_at = "running", None, None
            step.attempts = 0
            continue
        db.delete(step)
        if isinstance(nodes[step.node], ActionNode):
            # Nothing went out, so a person is asked again, with the accounts as they are now.
            db.execute(
                delete(WorkflowStep).where(
                    WorkflowStep.org_id == run.org_id,
                    WorkflowStep.run_id == run.id,
                    WorkflowStep.node == graph.into(step.node)[0].source,
                )
            )
    run.status, run.error, run.finished_at, run.cancel_requested = "queued", None, None, False


def submit(run_id: int) -> None:
    _pool.submit(execute, run_id)


# --- The clock -----------------------------------------------------------------------------


def tick(now: datetime) -> list[int]:
    """Start what is due and close approvals that ran out. Returns the runs to work on."""
    ready = []
    with SessionLocal() as db:
        overdue = db.scalars(
            select(Approval)
            .where(
                Approval.workflow_run_id.is_not(None),
                Approval.status == "pending",
                Approval.expires_at <= now,
            )
            .with_for_update(skip_locked=True)
        ).all()
        for approval in overdue:
            approval.status = "expired"
            ready.append(settle(db, approval))
        db.commit()
    with SessionLocal() as db:
        due = db.scalars(
            select(Workflow.id)
            .join(Organization, Organization.id == Workflow.org_id)
            # Nothing starts during an emergency stop. Afterwards a missed slot runs once.
            .where(Workflow.enabled, Workflow.next_run_at <= now, ~Organization.agents_paused)
        ).all()
    for workflow_id in due:
        with SessionLocal() as db:
            workflow = db.scalar(
                select(Workflow)
                .where(Workflow.id == workflow_id, Workflow.enabled, Workflow.next_run_at <= now)
                .with_for_update(skip_locked=True)
            )
            if workflow is None or workflow.next_run_at is None:
                continue
            try:
                key = f"schedule:{workflow.next_run_at.isoformat()}"
                run, new = start_automatic(db, workflow, "schedule", key)
                if new:
                    ready.append(run.id)
                schedule_next(workflow, now)
            except CannotStart as reason:
                # Still due, so the next tick tries again, unless it was just turned off.
                log.warning("schedule_delayed", workflow_id=workflow_id, reason=str(reason))
            db.commit()
    return ready


def _run_clock() -> None:
    while not _shutting_down.wait(TICK_SECONDS):
        try:
            for run_id in tick(datetime.now(UTC)):
                submit(run_id)
        except Exception:
            log.exception("workflow_clock_failed")


def start_up() -> None:
    """Pick up the runs a restart cut off, and start the clock."""
    global _ticker
    with SessionLocal() as db:
        db.execute(
            update(WorkflowRun).where(WorkflowRun.status == "running").values(status="queued")
        )
        db.commit()
        queued = db.scalars(
            select(WorkflowRun.id).where(WorkflowRun.status == "queued").order_by(WorkflowRun.id)
        ).all()
    for run_id in queued:
        submit(run_id)
    _ticker = threading.Thread(target=_run_clock, name="workflow-clock", daemon=True)
    _ticker.start()


def shut_down() -> None:
    _shutting_down.set()
    _pool.shutdown(wait=False, cancel_futures=True)


def fresh_key() -> str:
    return f"click:{uuid.uuid4().hex}"
