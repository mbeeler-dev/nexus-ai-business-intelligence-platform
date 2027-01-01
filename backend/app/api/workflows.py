"""Workflow Studio: saving, running and following workflows, and the address webhooks call."""

import json
import time
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from hmac import compare_digest
from secrets import token_urlsafe
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import distinct_on

from app.api.agents import visible
from app.api.assistant import owner_key, provider_for
from app.api.deps import DB, Analyst, Viewer
from app.db import confine
from app.integrations import vault
from app.integrations.connectors import CARRIERS, CONNECTORS, sign
from app.models import (
    AuditLog,
    Connection,
    Notification,
    Run,
    User,
    Workflow,
    WorkflowRun,
    WorkflowStep,
)
from app.security import throttle
from app.workflows import engine
from app.workflows.graph import Graph, Problem, problems
from app.workflows.sources import SOURCES
from app.workflows.templates import TEMPLATES, from_template

router = APIRouter(tags=["workflows"])
MAX_WORKFLOWS = 100
MAX_HOOK_BYTES = 256 * 1024
HOOK_SECONDS = 300
MAX_HOOK_ROWS = 200

RunState = Literal["queued", "running", "waiting", "completed", "failed", "cancelled"]
StepState = Literal["running", "waiting", "completed", "failed", "skipped"]


class WorkflowRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    workflow_id: int
    version: int
    trigger: str
    status: RunState
    cancel_requested: bool
    requested_by: str
    mode: Literal["deterministic", "live"]
    error: str | None
    created_at: datetime
    finished_at: datetime | None


class WorkflowOut(BaseModel):
    id: int
    name: str
    description: str
    graph: Graph
    version: int
    enabled: bool
    template: str | None
    minutes_saved: int | None
    next_run_at: datetime | None
    has_webhook_secret: bool
    saved_by: str
    updated_at: datetime
    problems: list[Problem]
    last_run: WorkflowRunOut | None


class WorkflowIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""
    graph: Graph
    minutes_saved: int | None = Field(default=None, ge=1, le=10_000)


class SaveIn(WorkflowIn):
    # The version that was edited, so nobody overwrites a change they haven't seen.
    version: int


class TemplateIn(BaseModel):
    template: str


class SwitchIn(BaseModel):
    enabled: bool


class StartIn(BaseModel):
    # Made by the browser for each click, so a repeated request starts only one run.
    key: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]{8,60}$")]


class StepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    node: str
    status: StepState
    branch: str | None
    attempts: int
    output: dict[str, Any]
    error: str | None
    model: str | None
    input_tokens: int
    output_tokens: int
    cost_usd: float | None
    started_at: datetime
    finished_at: datetime | None


class RunDetail(BaseModel):
    run: WorkflowRunOut
    # As it was when the run started.
    graph: Graph
    steps: list[StepOut]


class SourceOut(BaseModel):
    key: str
    title: str
    description: str
    fields: dict[str, str]
    # The service it needs, and whether that is connected. None for the company's own records.
    service: str | None
    ready: bool


class ActionOut(BaseModel):
    key: str
    service: str | None
    account: str | None


class TemplateOut(BaseModel):
    key: str
    name: str
    description: str


class CatalogOut(BaseModel):
    sources: list[SourceOut]
    actions: list[ActionOut]
    templates: list[TemplateOut]
    mode: Literal["deterministic", "live"]


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    workflow_id: int
    workflow_run_id: int
    title: str
    text: str
    created_at: datetime


class AutomationOut(BaseModel):
    """The last 30 days, for the Command Center. Demo visitors' runs are not counted."""

    workflows: int
    enabled: int
    in_progress: int
    completed: int
    failed: int
    # The team's own estimates times the runs that finished. None when nobody entered one.
    minutes_saved: int | None
    # Finished runs of workflows without an estimate, which the figure leaves out.
    without_estimate: int


class SecretOut(BaseModel):
    secret: str


def _audit(db: DB, user: User, action: str, **detail: Any) -> None:
    db.add(AuditLog(org_id=user.org_id, user_id=user.id, action=action, detail=detail))


def _workflow(db: DB, user: User, workflow_id: int, *, lock: bool = False) -> Workflow:
    query = select(Workflow).where(
        Workflow.id == workflow_id, Workflow.org_id == user.org_id, ~Workflow.archived
    )
    found = db.scalar(query.with_for_update() if lock else query)
    if found is None:
        raise HTTPException(404, "Workflow not found.")
    return found


def _out(request: Request, user: User, db: DB, rows: Sequence[Workflow]) -> list[WorkflowOut]:
    latest = {
        run.workflow_id: run
        for run in db.scalars(
            select(WorkflowRun)
            .where(
                visible(request, user, WorkflowRun),
                WorkflowRun.workflow_id.in_([w.id for w in rows]),
            )
            .ext(distinct_on(WorkflowRun.workflow_id))
            .order_by(WorkflowRun.workflow_id, WorkflowRun.id.desc())
        )
    }
    names = dict(db.execute(select(User.id, User.name).where(User.org_id == user.org_id)).all())
    result = []
    for w in rows:
        graph = Graph.model_validate(w.graph)
        run = latest.get(w.id)
        result.append(
            WorkflowOut(
                id=w.id,
                name=w.name,
                description=w.description,
                graph=graph,
                version=w.version,
                enabled=w.enabled,
                template=w.template,
                minutes_saved=w.minutes_saved,
                next_run_at=w.next_run_at,
                has_webhook_secret=w.webhook_secret is not None,
                saved_by=names[w.owner_id],
                updated_at=w.updated_at,
                problems=problems(graph),
                last_run=WorkflowRunOut.model_validate(run) if run else None,
            )
        )
    return result


@router.get("/workflows")
def list_workflows(request: Request, user: Viewer, db: DB) -> list[WorkflowOut]:
    rows = db.scalars(
        select(Workflow)
        .where(Workflow.org_id == user.org_id, ~Workflow.archived)
        .order_by(Workflow.id)
    ).all()
    return _out(request, user, db, rows)


@router.get("/workflows/catalog")
def catalog(user: Viewer, db: DB) -> CatalogOut:
    accounts = dict(
        db.execute(
            select(Connection.provider, Connection.account).where(
                Connection.org_id == user.org_id, Connection.status == "connected"
            )
        ).all()
    )
    return CatalogOut(
        sources=[
            SourceOut(
                key=key,
                title=s.title,
                description=s.description,
                fields=s.fields,
                service=CONNECTORS[s.provider].title if s.provider else None,
                ready=s.provider is None or s.provider in accounts,
            )
            for key, s in SOURCES.items()
        ],
        actions=[
            ActionOut(key="log_decision", service=None, account=None),
            *(
                ActionOut(key=key, service=CONNECTORS[p].title, account=accounts.get(p))
                for key, p in CARRIERS.items()
            ),
        ],
        templates=[
            TemplateOut(key=key, name=name, description=description)
            for key, (name, description, _) in TEMPLATES.items()
        ],
        mode="live" if provider_for(user) else "deterministic",
    )


@router.get("/workflows/summary")
def summary(user: Viewer, db: DB) -> AutomationOut:
    since = datetime.now(UTC) - timedelta(days=30)
    total, enabled = db.execute(
        select(func.count(), func.count().filter(Workflow.enabled)).where(
            Workflow.org_id == user.org_id, ~Workflow.archived
        )
    ).one()
    done = WorkflowRun.status == "completed"
    progress, completed, failed, minutes, without = db.execute(
        select(
            func.count().filter(WorkflowRun.status.in_(("queued", "running", "waiting"))),
            func.count().filter(done, WorkflowRun.finished_at >= since),
            func.count().filter(WorkflowRun.status == "failed", WorkflowRun.finished_at >= since),
            func.sum(WorkflowRun.minutes_saved).filter(done, WorkflowRun.finished_at >= since),
            func.count().filter(
                done, WorkflowRun.finished_at >= since, WorkflowRun.minutes_saved.is_(None)
            ),
        ).where(WorkflowRun.org_id == user.org_id, ~WorkflowRun.owner_key.startswith("session:"))
    ).one()
    return AutomationOut(
        workflows=total,
        enabled=enabled,
        in_progress=progress,
        completed=completed,
        failed=failed,
        minutes_saved=minutes,
        without_estimate=without,
    )


@router.post("/workflows/check")
def check(body: Graph, user: Viewer) -> list[Problem]:
    """What is still missing, while someone is editing. Saves nothing."""
    return problems(body)


def _add(db: DB, user: User, workflow: Workflow) -> None:
    count = select(func.count()).where(Workflow.org_id == user.org_id, ~Workflow.archived)
    if (db.scalar(count) or 0) >= MAX_WORKFLOWS:
        raise HTTPException(409, f"A company can have up to {MAX_WORKFLOWS} workflows.")
    db.add(workflow)
    db.flush()
    _audit(db, user, "workflow.create", workflow_id=workflow.id, name=workflow.name)
    db.commit()


@router.post("/workflows", status_code=201)
def create(body: WorkflowIn, request: Request, user: Analyst, db: DB) -> WorkflowOut:
    workflow = Workflow(
        org_id=user.org_id,
        owner_id=user.id,
        **body.model_dump(mode="json"),
    )
    _add(db, user, workflow)
    return _out(request, user, db, [workflow])[0]


@router.post("/workflows/from-template", status_code=201)
def create_from_template(body: TemplateIn, request: Request, user: Analyst, db: DB) -> WorkflowOut:
    if body.template not in TEMPLATES:
        raise HTTPException(404, "Template not found.")
    workflow = from_template(body.template, user.org_id, user.id)
    _add(db, user, workflow)
    return _out(request, user, db, [workflow])[0]


@router.post("/workflows/{workflow_id}")
def save(workflow_id: int, body: SaveIn, request: Request, user: Analyst, db: DB) -> WorkflowOut:
    workflow = _workflow(db, user, workflow_id, lock=True)
    if workflow.version != body.version:
        raise HTTPException(
            409, "Someone saved a newer version. Reload the page to see it before you save."
        )
    changes = body.model_dump(mode="json", exclude={"version"})
    for name, value in changes.items():
        setattr(workflow, name, value)
    workflow.version += 1
    # From now on it runs with this person's rights, because these are their steps.
    workflow.owner_id = user.id
    trigger = body.graph.trigger()
    if problems(body.graph) or trigger is None or trigger.on == "manual":
        workflow.enabled = False
    engine.schedule_next(workflow, datetime.now(UTC))
    _audit(db, user, "workflow.save", workflow_id=workflow.id, version=workflow.version)
    db.commit()
    return _out(request, user, db, [workflow])[0]


@router.post("/workflows/{workflow_id}/switch")
def switch(
    workflow_id: int, body: SwitchIn, request: Request, user: Analyst, db: DB
) -> WorkflowOut:
    """Turn the automatic trigger on or off. Whoever turns it on lends it their rights."""
    workflow = _workflow(db, user, workflow_id, lock=True)
    if body.enabled:
        graph = Graph.model_validate(workflow.graph)
        if found := problems(graph):
            raise HTTPException(409, f"Finish the workflow first: {found[0].message}")
        trigger = graph.trigger()
        if trigger is None or trigger.on == "manual":
            raise HTTPException(409, "This workflow is started by hand. Change its trigger first.")
        if trigger.on == "webhook" and workflow.webhook_secret is None:
            raise HTTPException(409, "Create the webhook's signing secret first.")
        workflow.owner_id = user.id
    workflow.enabled = body.enabled
    engine.schedule_next(workflow, datetime.now(UTC))
    _audit(db, user, f"workflow.turn_{'on' if body.enabled else 'off'}", workflow_id=workflow.id)
    db.commit()
    return _out(request, user, db, [workflow])[0]


@router.post("/workflows/{workflow_id}/secret")
def make_secret(workflow_id: int, user: Analyst, db: DB) -> SecretOut:
    """A new signing secret for the webhook. It is shown this once, and the old one stops."""
    workflow = _workflow(db, user, workflow_id, lock=True)
    secret = token_urlsafe(32)
    try:
        workflow.webhook_secret = vault.seal({"secret": secret})
    except vault.VaultError as error:
        raise HTTPException(409, str(error)) from error
    _audit(db, user, "workflow.new_secret", workflow_id=workflow.id)
    db.commit()
    return SecretOut(secret=secret)


@router.delete("/workflows/{workflow_id}", status_code=204)
def remove(workflow_id: int, user: Analyst, db: DB) -> None:
    """Takes it out of the studio. Its history stays, and runs in progress finish."""
    workflow = _workflow(db, user, workflow_id, lock=True)
    workflow.archived, workflow.enabled = True, False
    workflow.next_run_at, workflow.webhook_secret = None, None
    _audit(db, user, "workflow.delete", workflow_id=workflow.id, name=workflow.name)
    db.commit()


# --- Runs ----------------------------------------------------------------------------------


@router.post("/workflows/{workflow_id}/runs", status_code=201, response_model=WorkflowRunOut)
def start_run(
    workflow_id: int, body: StartIn, request: Request, user: Viewer, db: DB
) -> WorkflowRun:
    key = owner_key(request, user)
    throttle(f"run:{key}", "That's a lot of runs. Try again in a few minutes.", limit=10)
    workflow = _workflow(db, user, workflow_id)
    try:
        run, new = engine.start(
            db,
            workflow,
            trigger="manual",
            key=f"click:{key}:{body.key}",
            owner_key=key,
            requested_by=user.name,
            role=user.role,
            live=provider_for(user) is not None,
        )
    except engine.CannotStart as error:
        raise HTTPException(409, str(error)) from error
    if new:
        _audit(db, user, "workflow.run", workflow_id=workflow.id, workflow_run_id=run.id)
    db.commit()
    if new:
        engine.submit(run.id)
    return run


def _run(db: DB, request: Request, user: User, run_id: int, *, lock: bool = False) -> WorkflowRun:
    query = select(WorkflowRun).where(WorkflowRun.id == run_id, visible(request, user, WorkflowRun))
    run = db.scalar(query.with_for_update() if lock else query)
    if run is None:
        raise HTTPException(404, "Run not found.")
    return run


def _may_change(request: Request, user: User, run: WorkflowRun) -> None:
    if run.owner_key != owner_key(request, user) and user.role not in ("admin", "owner"):
        raise HTTPException(403, "Only the person who started a run or an admin can do this.")


@router.get("/workflow-runs", response_model=list[WorkflowRunOut])
def list_runs(
    request: Request, user: Viewer, db: DB, workflow_id: int | None = None
) -> Sequence[WorkflowRun]:
    query = select(WorkflowRun).where(visible(request, user, WorkflowRun))
    if workflow_id is not None:
        query = query.where(WorkflowRun.workflow_id == workflow_id)
    return db.scalars(query.order_by(WorkflowRun.id.desc()).limit(30)).all()


@router.get("/workflow-runs/{run_id}")
def read_run(run_id: int, request: Request, user: Viewer, db: DB) -> RunDetail:
    run = _run(db, request, user, run_id)
    steps = db.scalars(
        select(WorkflowStep)
        .where(WorkflowStep.org_id == user.org_id, WorkflowStep.run_id == run.id)
        .order_by(WorkflowStep.id)
    ).all()
    return RunDetail(
        run=WorkflowRunOut.model_validate(run),
        graph=Graph.model_validate(run.graph),
        steps=[StepOut.model_validate(s) for s in steps],
    )


@router.post("/workflow-runs/{run_id}/cancel", status_code=204)
def cancel_run(run_id: int, request: Request, user: Viewer, db: DB) -> None:
    run = _run(db, request, user, run_id, lock=True)
    _may_change(request, user, run)
    if run.finished_at is not None:
        raise HTTPException(409, "This run has already ended.")
    run.cancel_requested = True
    if run.status == "waiting":
        # Nobody is working on it, so it ends here.
        run.status, run.error = "cancelled", "The run was cancelled."
        run.finished_at = datetime.now(UTC)
        engine.withdraw(db, run)
    # The agents working for it stop as well.
    agent_runs = select(WorkflowStep.output["agent_run_id"].as_integer()).where(
        WorkflowStep.org_id == user.org_id,
        WorkflowStep.run_id == run.id,
        WorkflowStep.status == "running",
    )
    db.execute(
        update(Run)
        .where(Run.org_id == user.org_id, Run.id.in_(agent_runs))
        .values(cancel_requested=True)
    )
    _audit(db, user, "workflow.cancel_run", workflow_run_id=run.id)
    db.commit()


@router.post("/workflow-runs/{run_id}/retry", response_model=WorkflowRunOut)
def retry_run(run_id: int, request: Request, user: Viewer, db: DB) -> WorkflowRun:
    """Carry on from the step that failed. What was already done is not done again."""
    throttle(
        f"run:{owner_key(request, user)}", "That's a lot of runs. Try again in a few minutes.", 10
    )
    run = _run(db, request, user, run_id, lock=True)
    _may_change(request, user, run)
    if run.status not in ("failed", "cancelled"):
        raise HTTPException(409, "Only a run that failed or was cancelled can be tried again.")
    try:
        engine.retry(db, run)
    except engine.CannotStart as error:
        raise HTTPException(409, str(error)) from error
    _audit(db, user, "workflow.retry_run", workflow_run_id=run.id)
    db.commit()
    engine.submit(run.id)
    return run


@router.get("/notifications", response_model=list[NotificationOut])
def notifications(request: Request, user: Viewer, db: DB) -> Sequence[Any]:
    return (
        db.execute(
            select(*Notification.__table__.columns, WorkflowRun.workflow_id)
            .join(
                WorkflowRun,
                (WorkflowRun.org_id == Notification.org_id)
                & (WorkflowRun.id == Notification.workflow_run_id),
            )
            .where(visible(request, user, WorkflowRun))
            .order_by(Notification.id.desc())
            .limit(30)
        )
        .mappings()
        .all()
    )


# --- Webhooks ------------------------------------------------------------------------------


async def _raw(request: Request) -> bytes:
    body = b""
    async for part in request.stream():
        body += part
        if len(body) > MAX_HOOK_BYTES:
            raise HTTPException(413, "A webhook can carry up to 256 KB.")
    return body


def _hook_rows(body: bytes) -> list[dict[str, Any]]:
    try:
        content = json.loads(body)
    except (ValueError, RecursionError) as error:
        raise HTTPException(422, "The body is not valid JSON.") from error
    rows = content.get("rows", [content]) if isinstance(content, dict) else None
    if (
        not isinstance(rows, list)
        or len(rows) > MAX_HOOK_ROWS
        or not all(
            isinstance(row, dict)
            and 0 < len(row) <= 40
            and all(
                len(name) <= 60
                and (value is None or isinstance(value, str | int | float))
                and len(str(value)) <= 4000
                for name, value in row.items()
            )
            for row in rows
        )
    ):
        raise HTTPException(
            422,
            "Send one flat object, or up to 200 of them as rows. Values are text, numbers, true, "
            "false or null.",
        )
    return rows


@router.post("/hooks/{workflow_id}", status_code=202)
def receive(
    workflow_id: int,
    db: DB,
    body: Annotated[bytes, Depends(_raw)],
    x_nexus_timestamp: Annotated[str, Header(max_length=20)] = "",
    x_nexus_signature: Annotated[str, Header(max_length=100)] = "",
    idempotency_key: Annotated[str, Header(max_length=100)] = "",
) -> dict[str, int | bool]:
    """Starts a workflow from outside. Whoever calls proves it with the shared secret."""
    refused = HTTPException(401, "The signature is not valid.")
    workflow = db.scalar(select(Workflow).where(Workflow.id == workflow_id, Workflow.enabled))
    if workflow is None or workflow.webhook_secret is None:
        raise refused
    trigger = Graph.model_validate(workflow.graph).trigger()
    if trigger is None or trigger.on != "webhook":
        raise refused
    if (
        not x_nexus_timestamp.isdecimal()
        or abs(time.time() - int(x_nexus_timestamp)) > HOOK_SECONDS
    ):
        raise refused
    try:
        secret = vault.unseal(workflow.webhook_secret)["secret"]
    except vault.VaultError as error:
        raise HTTPException(503, "This webhook needs a new secret.") from error
    expected = sign(secret, x_nexus_timestamp, body)
    if not compare_digest(expected.encode(), x_nexus_signature.encode()):
        raise refused
    confine(db, workflow.org_id)
    # After the signature, so that strangers can't use up the allowance.
    throttle(f"hook:{workflow_id}", "Too many calls. Try again later.", limit=60)
    # Without a key of its own, the same signed message still counts only once.
    key = f"hook:{idempotency_key or expected}"
    try:
        run, new = engine.start_automatic(db, workflow, "webhook", key, {"rows": _hook_rows(body)})
    except engine.CannotStart as error:
        db.commit()
        raise HTTPException(409, "This workflow can't start now.") from error
    db.commit()
    if new:
        engine.submit(run.id)
    return {"run_id": run.id, "new": new}
