from collections.abc import Sequence
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import func, or_, select, text
from sqlalchemy.dialects.postgresql import insert

from app.ai import workforce
from app.ai.agents import AGENTS, SPECIALISTS, output_schema
from app.ai.tools import TOOLS
from app.api.assistant import owner_key, provider_for
from app.api.deps import DB, Admin, Viewer
from app.models import (
    AgentSetting,
    AgentTask,
    Approval,
    AuditLog,
    Organization,
    Run,
    RunEvent,
    WorkflowRun,
)
from app.schemas import (
    AgentOut,
    AgentSettingsIn,
    AgentStats,
    AgentToolOut,
    ApprovalIn,
    ApprovalOut,
    EventOut,
    PauseIn,
    RunDetailOut,
    RunIn,
    RunOut,
    TaskOut,
    WorkforceOut,
)
from app.security import roles_up_to, throttle
from app.services import approvals
from app.workflows import engine

router = APIRouter(tags=["agents"])
MAX_ACTIVE_RUNS = 5


def visible(request: Request, user: Viewer, runs: type[Run | WorkflowRun]) -> Any:
    """Which runs this user may see. Results can quote anything the person who asked could read,
    so they stay with that role and above. Demo visitors only see their own."""
    key = owner_key(request, user)
    if key.startswith("session:"):
        mine = runs.owner_key == key
    else:
        mine = or_(
            runs.owner_key == key,
            ~runs.owner_key.startswith("session:") & runs.access_role.in_(roles_up_to(user.role)),
        )
    return (runs.org_id == user.org_id) & mine


def _visible(request: Request, user: Viewer) -> Any:
    return visible(request, user, Run)


def _visible_approvals(request: Request, user: Viewer) -> Any:
    """Approvals are as visible as the run that asked, whichever kind it is."""
    return (Approval.org_id == user.org_id) & or_(
        Approval.run_id.in_(select(Run.id).where(visible(request, user, Run))),
        Approval.workflow_run_id.in_(
            select(WorkflowRun.id).where(visible(request, user, WorkflowRun))
        ),
    )


def _run(db: DB, request: Request, user: Viewer, run_id: int) -> Run:
    run = db.scalar(select(Run).where(Run.id == run_id, _visible(request, user)))
    if run is None:
        raise HTTPException(404, "Run not found.")
    return run


def _audit(db: DB, user: Viewer, action: str, **detail: Any) -> None:
    db.add(AuditLog(org_id=user.org_id, user_id=user.id, action=action, detail=detail))


@router.get("/agents")
def list_agents(request: Request, user: Viewer, db: DB) -> WorkforceOut:
    visible = select(Run.id).where(_visible(request, user), Run.kind != "evaluation")
    rows = db.execute(
        select(
            AgentTask.agent,
            func.count().filter(AgentTask.status == "running").label("working"),
            func.count().filter(AgentTask.status == "completed").label("completed"),
            func.count().filter(AgentTask.status == "failed").label("failed"),
            func.coalesce(func.sum(AgentTask.attempts - 1), 0).label("retried"),
            func.avg(func.extract("epoch", AgentTask.finished_at - AgentTask.started_at))
            .filter(AgentTask.status == "completed")
            .label("average_seconds"),
            func.sum(AgentTask.input_tokens + AgentTask.output_tokens).label("tokens"),
            func.sum(AgentTask.cost_usd).label("cost_usd"),
            func.count()
            .filter(AgentTask.cost_usd.is_(None) & AgentTask.finished_at.is_not(None))
            .label("unpriced"),
        )
        .where(AgentTask.org_id == user.org_id, AgentTask.run_id.in_(visible))
        .group_by(AgentTask.agent)
    ).mappings()
    tasks = {row["agent"]: row for row in rows}
    kinds = func.jsonb_array_elements(AgentTask.output["statements"]).table_valued(
        "value", joins_implicitly=True
    )
    kind = kinds.c.value.op("->>")(text("'kind'"))
    checked = {
        agent: (verified, total)
        for agent, verified, total in db.execute(
            select(
                AgentTask.agent,
                func.count().filter(kind != "unverified"),
                func.count(),
            )
            .select_from(AgentTask)
            .join(kinds, text("true"))
            .where(
                AgentTask.org_id == user.org_id,
                AgentTask.run_id.in_(visible),
                AgentTask.status == "completed",
                kind.in_(("fact", "calculation", "unverified")),
            )
            .group_by(AgentTask.agent)
        )
    }
    settings = workforce.load_settings(db, user.org_id)

    def stats(key: str) -> AgentStats:
        if (row := tasks.get(key)) is None:
            return AgentStats()
        verified, total = checked.get(key, (0, 0))
        return AgentStats(
            completed=row["completed"],
            failed=row["failed"],
            retried=row["retried"],
            average_seconds=row["average_seconds"],
            tokens=row["tokens"],
            cost_usd=None if row["unpriced"] else row["cost_usd"] or 0,
            verified_statements=verified,
            checked_statements=total,
        )

    provider = provider_for(user)
    return WorkforceOut(
        paused=db.get_one(Organization, user.org_id).agents_paused,
        mode="live" if provider else "deterministic",
        model=provider.model if provider else None,
        agents=[
            AgentOut(
                key=key,
                title=agent.title,
                role=agent.role,
                tools=[
                    AgentToolOut(name=name, description=TOOLS[name][0])
                    for name in TOOLS
                    if name in agent.tools
                ],
                actions=list(agent.proposes),
                input_schema=RunIn.model_json_schema(),
                output_schema=output_schema(key),
                settings=settings[key],
                working=key in tasks and tasks[key]["working"] > 0,
                stats=stats(key),
            )
            for key, agent in AGENTS.items()
        ],
    )


@router.post("/agents/pause", status_code=204)
def pause(body: PauseIn, user: Admin, db: DB) -> None:
    """The emergency stop, for agents and workflows. Both notice before their next step, tool or
    model call, and before each thing they send."""
    db.get_one(Organization, user.org_id).agents_paused = body.paused
    _audit(db, user, "agents.stop" if body.paused else "agents.resume")
    db.commit()


@router.post("/agents/{key}/settings", status_code=204)
def save_settings(key: str, body: AgentSettingsIn, user: Admin, db: DB) -> None:
    if key not in AGENTS:
        raise HTTPException(404, "Agent not found.")
    values = {**body.model_dump(), "model": body.model or None}
    db.execute(
        insert(AgentSetting)
        .values(org_id=user.org_id, agent=key, **values)
        .on_conflict_do_update(index_elements=["org_id", "agent"], set_=values)
    )
    _audit(db, user, "agent.settings", agent=key, **values)
    db.commit()


@router.get("/runs", response_model=list[RunOut])
def list_runs(
    request: Request, user: Viewer, db: DB, kind: Literal["team", "research"] = "team"
) -> Sequence[Run]:
    return db.scalars(
        select(Run)
        .where(_visible(request, user), Run.kind == kind)
        .order_by(Run.id.desc())
        .limit(30)
    ).all()


@router.post("/runs", status_code=201, response_model=RunOut)
def start_run(body: RunIn, request: Request, user: Viewer, db: DB) -> Run:
    key = owner_key(request, user)
    throttle(f"run:{key}", "That's a lot of runs. Try again in a few minutes.", limit=10)
    # Locked so that two requests can't both take the last free place.
    organization = db.get_one(Organization, user.org_id, with_for_update=True)
    if organization.agents_paused:
        raise HTTPException(409, "Agents are stopped. An administrator can turn them back on.")
    settings = workforce.load_settings(db, user.org_id)
    if body.kind == "research" and not settings["research"].enabled:
        raise HTTPException(409, "The Research agent is turned off.")
    if body.kind == "team" and not settings["executive"].enabled:
        raise HTTPException(409, "The Executive agent is turned off, so nobody can assign work.")
    if body.kind == "team" and not any(settings[key].enabled for key in SPECIALISTS):
        raise HTTPException(409, "Every specialist agent is turned off.")
    active = select(func.count()).where(
        Run.org_id == user.org_id, Run.status.in_(("queued", "running"))
    )
    if (db.scalar(active) or 0) >= MAX_ACTIVE_RUNS:
        raise HTTPException(429, "Other runs are still in progress. Try again when one finishes.")
    run = Run(
        org_id=user.org_id,
        kind=body.kind,
        objective=body.objective,
        status="queued",
        owner_key=key,
        requested_by=user.name,
        access_role=user.role,
        mode="live" if provider_for(user) else "deterministic",
    )
    db.add(run)
    db.flush()
    _audit(db, user, "run.start", run_id=run.id, kind=run.kind)
    db.commit()
    workforce.submit(run.id)
    return run


@router.get("/runs/{run_id}")
def read_run(run_id: int, request: Request, user: Viewer, db: DB) -> RunDetailOut:
    run = _run(db, request, user, run_id)

    def rows(model: Any) -> Any:
        return db.scalars(
            select(model)
            .where(model.org_id == user.org_id, model.run_id == run.id)
            .order_by(model.id)
        ).all()

    return RunDetailOut(
        run=RunOut.model_validate(run),
        tasks=[TaskOut.model_validate(t) for t in rows(AgentTask)],
        events=[EventOut.model_validate(e) for e in rows(RunEvent)],
        approvals=[ApprovalOut.model_validate(a) for a in rows(Approval)],
    )


@router.post("/runs/{run_id}/cancel", status_code=204)
def cancel_run(run_id: int, request: Request, user: Viewer, db: DB) -> None:
    run = _run(db, request, user, run_id)
    if run.owner_key != owner_key(request, user) and user.role not in ("admin", "owner"):
        raise HTTPException(403, "Only the person who started a run or an admin can cancel it.")
    if run.status not in ("queued", "running"):
        raise HTTPException(409, "This run has already ended.")
    run.cancel_requested = True
    _audit(db, user, "run.cancel", run_id=run.id)
    db.commit()


@router.get("/approvals", response_model=list[ApprovalOut])
def list_approvals(request: Request, user: Viewer, db: DB) -> Sequence[Approval]:
    approvals.expire(db, user.org_id)
    db.commit()
    return db.scalars(
        select(Approval)
        .where(_visible_approvals(request, user))
        .order_by((Approval.status == "pending").desc(), Approval.id.desc())
        .limit(100)
    ).all()


@router.post("/approvals/{approval_id}", response_model=ApprovalOut)
def decide_approval(
    approval_id: int, body: ApprovalIn, request: Request, user: Admin, db: DB
) -> Approval:
    approval = db.scalar(
        select(Approval).where(Approval.id == approval_id, _visible_approvals(request, user))
    )
    if approval is None:
        raise HTTPException(404, "Request not found.")
    try:
        approvals.decide(db, user, approval, body.approve, body.note)
    except approvals.CannotDecide as error:
        raise HTTPException(409, str(error)) from error
    # Only a saved decision may have effects outside this transaction.
    if approval.workflow_run_id is not None:
        run_id = engine.settle(db, approval)
        db.commit()
        engine.submit(run_id)
    else:
        db.commit()
        if approval.status == "approved" and approval.action == "send_email":
            approvals.send_email(db, approval)
    return approval
