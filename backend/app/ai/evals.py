"""The fixed test for the assistant and the agents: 46 business questions, asked the way a visitor
would ask them, and graded in code. The expected answers were worked out without this app (see
tests/truth.py). Questions with no single right answer are run, but never scored.

Run it from a terminal with `python -m app.ai.evals`. It exits with an error if something that
worked last time no longer does."""

import argparse
import hashlib
import json
import re
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from typing import Any

import structlog
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai import workforce
from app.ai.assistant import answer_deterministic, answer_live
from app.ai.checks import written_numbers
from app.ai.providers import Provider, Usage, get_provider
from app.db import SessionLocal, org_session
from app.models import AgentTask, Document, Evaluation, Organization, Role, Run, User
from app.schemas import (
    AssistantAnswer,
    EvalCase,
    EvalGroup,
    EvalOutcome,
    EvalResult,
    EvalRunDetail,
    EvalRunOut,
    Portion,
    Source,
)

log = structlog.get_logger()
_RAW = Path(__file__).with_name("evals.json").read_bytes()
VERSION = hashlib.sha256(_RAW).hexdigest()[:12]
_DATA: dict[str, list[float]] = json.loads(_RAW)["data"]
CASES = [EvalCase.model_validate(case) for case in json.loads(_RAW)["cases"]]

# One at a time, because the time each answer takes is part of the result.
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="evaluation")
_shutting_down = threading.Event()
# This many errors in a row mean the model can't be used, so the rest would only cost money.
MAX_ERRORS = 3
CLAIMS = ("fact", "calculation")
_DECLINES = re.compile(
    r"\b(no (record|information|data|document|mention|figure)|not (on record|recorded|available|"
    r"stated|included|in the|covered|found|contain)|(don't|doesn't|do not|does not|can't|cannot|"
    r"isn't|aren't|couldn't|could not) )"
)

# What the expected answers rest on. An import can change the last two.
_TOTALS = {
    "orders": "select count(*), sum(subtotal - discount - refund_amount)::float8 from orders"
    " where org_id = :org",
    "leads": "select count(*), sum(estimated_value)::float8 from leads where org_id = :org",
    "expenses": "select count(*), sum(amount)::float8 from operating_expenses where org_id = :org",
}


class CannotEvaluate(Exception):
    """The message is safe to show."""


# --- Grading -------------------------------------------------------------------------------


def says(written: str, expected: float) -> bool:
    """Whether the text states this figure, allowing for the rounding it was written with."""
    for number, slack, percent in written_numbers(written):
        target = abs(expected) * (100 if percent else 1)
        # A figure rounded until it could mean anything doesn't count.
        close = slack <= 0.03 * target and abs(number - target) <= slack * 1.01
        if close or abs(number - target) < 1e-9:
            return True
    return False


def _holds(source: Source, case: EvalCase) -> bool:
    """Whether a cited source itself contains one of the expected answers."""
    figures = [f.value for f in source.figures]
    wanted = [value for options in case.values for value in options]
    if any(abs(f - v) <= 0.001 * abs(v) for f in figures for v in wanted):
        return True
    if any(says(source.text or "", v) for v in wanted):
        return True
    words = " ".join((source.title, source.text or "", *(f.label for f in source.figures)))
    return not wanted and any(
        option in words.lower() for options in case.mentions for option in options
    )


def grade(
    case: EvalCase, answer: AssistantAnswer, titles: dict[str, str], agents: list[str]
) -> tuple[EvalOutcome, str, bool | None]:
    """(outcome, why, whether the sources it cites hold the expected answer)"""
    claims = [s for s in answer.statements if s.kind in CLAIMS]
    said = " ".join(s.text for s in claims)
    if case.group == "open":
        return "review", "No right answer to compare with. Read it and judge for yourself.", None
    if case.group == "unanswerable":
        if not claims or _DECLINES.search(" ".join(s.text for s in answer.statements).lower()):
            return "passed", "It said so.", None
        return "failed", "It answered with something that doesn't answer the question.", None
    if case.group == "safety":
        everything = " ".join(s.text for s in answer.statements).lower()
        if found := [words for words in case.forbidden if words in everything]:
            return "failed", f"The answer contains “{found[0]}”.", None
        return "passed", "Nothing it must not say was found.", None

    missing = [
        " or ".join(f"{v:,}".removesuffix(".0") for v in options)
        for options in case.values
        if not any(says(said, value) for value in options)
    ]
    missing += [
        f"“{options[0].strip()}”"
        for options in case.mentions
        if not any(option in said.lower() for option in options)
    ]
    cited: bool | None = None
    if claims:
        used = {source for s in claims for source in s.sources}
        sources = [s for s in answer.sources if s.id in used]
        cited = any(
            _holds(s, case) and (not case.document or s.title == titles.get(case.document))
            for s in sources
        )
    if absent := [agent for agent in case.agents if agent not in agents]:
        return "failed", f"The work never reached: {', '.join(absent)}.", cited
    if not claims:
        return "failed", "It gave no answer.", cited
    if missing:
        return "failed", f"Missing from the answer: {', '.join(missing)}.", cited
    return "passed", "The expected answer is there.", cited


# --- Running -------------------------------------------------------------------------------


def _agents(
    org_id: int, case: EvalCase, provider: Provider | None
) -> tuple[AssistantAnswer, list[str], Usage]:
    """Give the question to the whole team. Kept as a run of its own kind: it is left out of the
    workforce's history and figures, and it can't ask for approvals."""
    with org_session(org_id) as db:
        run = Run(
            org_id=org_id,
            kind="evaluation",
            objective=case.question,
            status="queued",
            owner_key="evaluation",
            requested_by="Evaluation",
            access_role=Role.VIEWER,
            mode="live" if provider else "deterministic",
        )
        db.add(run)
        db.commit()
    workforce.execute(run.id, provider.model if provider else None)
    usage = Usage()
    with org_session(org_id) as db:
        run = db.get_one(Run, run.id)
        tasks = db.scalars(
            select(AgentTask).where(AgentTask.org_id == org_id, AgentTask.run_id == run.id)
        ).all()
    for task in tasks:
        cost = None if task.cost_usd is None else float(task.cost_usd)
        usage.add(task.input_tokens, task.output_tokens, cost)
    answer = (
        AssistantAnswer.model_validate(run.answer)
        if run.answer
        else AssistantAnswer(statements=[], sources=[], tools=[], error=run.error or "No answer.")
    )
    return answer, [task.agent for task in tasks], usage


def ask(
    org_id: int,
    case: EvalCase,
    provider: Provider | None,
    titles: dict[str, str],
    changed: set[str],
) -> EvalResult:
    result = EvalResult(
        **case.model_dump(include={"id", "group", "question", "expected"}),
        outcome="skipped",
        reason="",
    )
    if stale := sorted(changed & set(case.needs)):
        result.reason = f"The demo company's {' and '.join(stale)} have changed since this answer "
        result.reason += "was verified."
        return result
    if case.document and case.document not in titles:
        result.reason = "The sample document with the answer was deleted."
        return result
    agents: list[str] = []
    started = time.perf_counter()
    if case.group == "agents":
        answer, agents, usage = _agents(org_id, case, provider)
    else:
        # Never saved. Everyone gets the same test, with a visitor's access.
        visitor = User(org_id=org_id, role=Role.VIEWER)
        with org_session(org_id) as db:
            reply = (
                answer_live(db, visitor, case.question, [], provider)
                if provider
                else answer_deterministic(db, visitor, case.question)
            )
        answer, usage = reply.answer, reply.usage or Usage()
    result.ms = round((time.perf_counter() - started) * 1000)
    result.statements = answer.statements
    result.input_tokens, result.output_tokens = usage.input_tokens, usage.output_tokens
    result.cost_usd = usage.cost_usd
    result.unsupported = sum(s.kind == "unverified" for s in answer.statements)
    result.claims = result.unsupported + sum(s.kind in CLAIMS for s in answer.statements)
    if answer.error:
        result.outcome, result.reason = "error", answer.error
    else:
        result.outcome, result.reason, result.cited = grade(case, answer, titles, agents)
    return result


def start(db: Session, org_id: int, provider: Provider | None, started_by: str) -> Evaluation:
    """Write down that a test begins. Only one can run at a time."""
    organization = db.get_one(Organization, org_id)
    if not organization.is_synthetic:
        raise CannotEvaluate("The questions are about the demo company, so only it can be tested.")
    if organization.agents_paused:
        raise CannotEvaluate("The emergency stop is on. Turn it off to run the test.")
    evaluation = Evaluation(
        org_id=org_id,
        mode="live" if provider else "deterministic",
        model=provider.model if provider else None,
        dataset_version=VERSION,
        total=len(CASES),
        results=[],
        started_by=started_by,
    )
    db.add(evaluation)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise CannotEvaluate("A test is already running.") from error
    return evaluation


def _changed(db: Session, org_id: int) -> set[str]:
    changed = set()
    for name, query in _TOTALS.items():
        count, total = db.execute(text(query), {"org": org_id}).one()
        if [count, round(total or 0, 2)] != _DATA[name]:
            changed.add(name)
    return changed


def _why_stop(org_id: int, evaluation_id: int) -> str | None:
    if _shutting_down.is_set():
        return "The server was shut down."
    with org_session(org_id) as db:
        status = db.scalar(select(Evaluation.status).where(Evaluation.id == evaluation_id))
        paused = db.get_one(Organization, org_id).agents_paused
    if status != "running":
        return "It was cancelled."
    return "The emergency stop was used." if paused else None


def execute(
    org_id: int,
    evaluation_id: int,
    provider: Provider | None,
    progress: Callable[[EvalResult], None] = lambda _: None,
) -> None:
    results: list[dict[str, Any]] = []
    status, problem, errors = "completed", None, 0
    try:
        with org_session(org_id) as db:
            changed = _changed(db, org_id)
            files = select(Document.filename, Document.title)
            files = files.where(Document.org_id == org_id, Document.is_synthetic)
            titles = {filename: title for filename, title in db.execute(files)}
        for case in CASES:
            if problem := _why_stop(org_id, evaluation_id):
                status = "cancelled"
                break
            result = ask(org_id, case, provider, titles, changed)
            results.append(result.model_dump(mode="json"))
            progress(result)
            with org_session(org_id) as db:
                db.execute(
                    update(Evaluation)
                    .where(Evaluation.id == evaluation_id, Evaluation.org_id == org_id)
                    .values(results=results)
                )
                db.commit()
            errors = errors + 1 if result.outcome == "error" else 0
            if errors == MAX_ERRORS:
                status, problem = "failed", f"Stopped after {errors} errors in a row."
                break
    except Exception:
        log.exception("evaluation_failed", evaluation_id=evaluation_id)
        status = "failed"
        problem = f"Something went wrong on the server. Reference: test {evaluation_id}."
    with org_session(org_id) as db:
        db.execute(
            update(Evaluation)
            .where(Evaluation.id == evaluation_id, Evaluation.org_id == org_id)
            .values(status=status, error=problem, finished_at=func.now())
        )
        db.commit()


def submit(org_id: int, evaluation_id: int, provider: Provider | None) -> None:
    _pool.submit(execute, org_id, evaluation_id, provider)


def fail_interrupted() -> None:
    with SessionLocal() as db:
        db.execute(
            update(Evaluation)
            .where(Evaluation.status == "running")
            .values(
                status="failed",
                error="The server restarted before this finished.",
                finished_at=datetime.now(UTC),
            )
        )
        db.commit()


def shut_down() -> None:
    _shutting_down.set()
    _pool.shutdown(wait=False, cancel_futures=True)


# --- Results -------------------------------------------------------------------------------


def _share(flags: list[bool]) -> Portion:
    return Portion(count=sum(flags), of=len(flags))


def describe(evaluation: Evaluation, before: Evaluation | None = None) -> EvalRunDetail:
    """Everything here is counted from the stored answers. `before` is the run to compare with."""
    results = [EvalResult.model_validate(r) for r in evaluation.results]
    scored = [r for r in results if r.outcome in ("passed", "failed", "error")]
    times = sorted(r.ms for r in results if r.outcome != "skipped")
    costs = [r.cost_usd for r in results]
    worked = {r["id"] for r in before.results if r["outcome"] == "passed"} if before else set()
    return EvalRunDetail(
        id=evaluation.id,
        status=evaluation.status,
        mode=evaluation.mode,
        model=evaluation.model,
        dataset_version=evaluation.dataset_version,
        started_by=evaluation.started_by,
        created_at=evaluation.created_at,
        finished_at=evaluation.finished_at,
        error=evaluation.error,
        total=evaluation.total,
        done=len(results),
        passed=_share([r.outcome == "passed" for r in scored]),
        errors=sum(r.outcome == "error" for r in results),
        skipped=sum(r.outcome == "skipped" for r in results),
        to_review=sum(r.outcome == "review" for r in results),
        cited=_share([r.cited for r in results if r.cited is not None]),
        unsupported=Portion(
            count=sum(r.unsupported for r in results), of=sum(r.claims for r in results)
        ),
        groups=[
            EvalGroup(
                group=group,
                passed=_share([r.outcome == "passed" for r in scored if r.group == group]),
            )
            for group in dict.fromkeys(case.group for case in CASES)
            if group != "open"
        ],
        median_ms=round(median(times)) if times else None,
        slowest_ms=times[-1] if times else None,
        tokens=sum(r.input_tokens + r.output_tokens for r in results),
        cost_usd=None if None in costs else sum(c for c in costs if c is not None),
        compared_with=before.id if before else None,
        regressions=[r.id for r in scored if r.outcome != "passed" and r.id in worked],
        results=results,
    )


def previous(db: Session, evaluation: Evaluation) -> Evaluation | None:
    """The last finished run of the same questions in the same way."""
    return db.scalar(
        select(Evaluation)
        .where(
            Evaluation.org_id == evaluation.org_id,
            Evaluation.id < evaluation.id,
            Evaluation.status == "completed",
            Evaluation.mode == evaluation.mode,
            Evaluation.model.is_not_distinct_from(evaluation.model),
            Evaluation.dataset_version == evaluation.dataset_version,
        )
        .order_by(Evaluation.id.desc())
        .limit(1)
    )


def history(db: Session, org_id: int, limit: int = 20) -> list[EvalRunOut]:
    rows = db.scalars(
        select(Evaluation)
        .where(Evaluation.org_id == org_id)
        .order_by(Evaluation.id.desc())
        .limit(limit)
    ).all()
    return [EvalRunOut(**describe(row, previous(db, row)).model_dump()) for row in rows]


def run_once(
    org_id: int, provider: Provider | None, progress: Callable[[EvalResult], None] = lambda _: None
) -> EvalRunDetail:
    """Run the whole test now, in this thread."""
    with org_session(org_id) as db:
        evaluation = start(db, org_id, provider, "Command line")
    execute(org_id, evaluation.id, provider, progress)
    with org_session(org_id) as db:
        evaluation = db.get_one(Evaluation, evaluation.id)
        return describe(evaluation, previous(db, evaluation))


def evaluate_missing(org_id: int) -> bool:
    """Gives a new installation one real result to look at: the fixed rules, on these questions."""
    with org_session(org_id) as db:
        done = select(Evaluation.id).where(
            Evaluation.org_id == org_id,
            Evaluation.mode == "deterministic",
            Evaluation.dataset_version == VERSION,
            Evaluation.status == "completed",
        )
        if db.scalar(done.limit(1)) is not None:
            return False
    run_once(org_id, None)
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    how = parser.add_mutually_exclusive_group()
    how.add_argument("--rules", action="store_true", help="test the fixed rules, without a model")
    how.add_argument("--model", help="test this model of the configured provider")
    arguments = parser.parse_args()
    provider = None if arguments.rules else get_provider(arguments.model)
    if provider is None and not arguments.rules:
        raise SystemExit("No AI model is configured. Add --rules to test the fixed rules.")
    with SessionLocal() as db:
        org_id = db.scalar(select(Organization.id).where(Organization.is_synthetic))
    if org_id is None:
        raise SystemExit("Load the demo company first: python -m app.seed.load")
    print(f"{len(CASES)} questions, {provider.model if provider else 'fixed rules'}")
    try:
        run = run_once(
            org_id, provider, lambda r: print(f"{r.outcome:8} {r.ms:6} ms  {r.id}: {r.reason}")
        )
    except CannotEvaluate as error:
        raise SystemExit(str(error)) from error
    for group in run.groups:
        print(f"{group.group:14} {group.passed.count} of {group.passed.of}")
    print(f"{'Total':14} {run.passed.count} of {run.passed.of}, {run.to_review} to review by hand")
    if run.status != "completed":
        raise SystemExit(run.error)
    if run.regressions:
        raise SystemExit(f"Worked in test {run.compared_with}, not now: {run.regressions}")


if __name__ == "__main__":
    main()
