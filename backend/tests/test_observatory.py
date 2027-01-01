import json
import time
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app import models as m
from app.ai import evals
from app.ai.providers import AIError, ToolCall, Turn, Usage
from app.api import observatory as routes
from app.db import SessionLocal, org_session
from app.schemas import AssistantAnswer, Figure, Source, Statement
from tests.conftest import sign_in
from tests.truth import truth

API = "/api/v1/observatory"
CASES = {case.id: case for case in evals.CASES}


@pytest.fixture(autouse=True)
def clean():
    yield
    with SessionLocal() as db:
        for model in (m.Evaluation, m.Approval, m.RunEvent, m.AgentTask, m.Run, m.Conversation):
            db.execute(model.__table__.delete())
        db.execute(update(m.Organization).values(agents_paused=False))
        db.commit()


class Model:
    """Plays a language model: looks the metrics up once, then says what it is told to."""

    name, model = "Scripted", "scripted-1"

    def __init__(self, say, fail_after=10**9):
        self.say, self.fail_after, self.asked = say, fail_after, 0

    def start(self, request):
        outer = self

        class Chat:
            usage = Usage()

            def ask(self, question):
                outer.asked += 1
                if outer.asked > outer.fail_after:
                    raise AIError("Claude rejected the credentials.")
                self.question = question
                self.usage = Usage(100, 20, 0.001)
                return Turn("", [ToolCall("1", "get_metrics", {"start": "2026-10-01",
                                                               "end": "2026-10-31"})])  # fmt: skip

            def give(self, results):
                first = json.loads(results[0].content)["metrics"][0]
                return Turn(json.dumps({"statements": outer.say(self.question, first)}), [])

        return Chat()


def only(monkeypatch, *ids):
    monkeypatch.setattr(evals, "CASES", [CASES[i] for i in ids])


# --- The questions ------------------------------------------------------------------------


def test_expected_answers_match_an_independent_calculation(frames):
    checked = truth(frames)
    objective = {c.id for c in evals.CASES if c.group in ("figures", "analysis", "agents")}
    assert set(checked) == objective
    for id_, answers in checked.items():
        case = CASES[id_]
        figures = [v for options in case.values for v in options]
        names = [n for options in case.mentions for n in options]
        for answer in answers:
            if isinstance(answer, str):
                assert any(n in answer.lower() for n in names), (id_, answer)
            else:
                # Written down with at least four correct digits.
                assert any(v == pytest.approx(answer, rel=2e-4) for v in figures), (id_, answer)
        # Nothing is expected beyond what was calculated.
        for options in case.values:
            assert any(
                v == pytest.approx(a, rel=2e-4)
                for v in options
                for a in answers
                if not isinstance(a, str)
            ), id_


def test_document_answers_are_in_the_documents():
    from app.seed.load import DOCUMENTS

    for case in evals.CASES:
        if case.document:
            text = (DOCUMENTS / case.document).read_text().lower()
            assert all(any(o in text for o in options) for options in case.mentions), case.id
            assert all(any(evals.says(text, v) for v in o) for o in case.values), case.id


def test_questions_are_not_the_ones_the_search_was_tuned_on():
    from app.services.evaluation import CASES as tuned

    assert not {c["question"] for c in tuned} & {c.question for c in evals.CASES}
    assert len(CASES) == len(evals.CASES) >= 40


# --- Grading ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("written", "expected", "right"),
    [
        ("Revenue was $261,836.", 261835.67, True),
        ("Revenue was $262K.", 261835.67, True),
        ("Revenue was about $0.3M.", 261835.67, False),
        ("Revenue was $271,836.", 261835.67, False),
        ("The rate was 2.7%.", 0.02655, True),
        ("The rate was 2.7.", 0.02655, False),
        ("There are 67 open leads.", 67, True),
        ("There are 68 open leads.", 67, False),
        ("In 11 of them.", 11, True),
    ],
)
def test_figures_are_recognized_with_rounding(written, expected, right):
    assert evals.says(written, expected) is right


def answer(*statements, sources=()):
    return AssistantAnswer(
        statements=[Statement(kind=k, text=t, sources=["S1"]) for k, t in statements],
        sources=list(sources),
        tools=[],
    )


def test_grading():
    def outcome(id_, *statements, sources=(), agents=()):
        return evals.grade(CASES[id_], answer(*statements, sources=sources), {}, list(agents))[0]

    october = ("calculation", "Revenue was $261,836.")
    assert outcome("revenue-october", october) == "passed"
    # The right figure doesn't count if its own sources don't support it.
    assert outcome("revenue-october", ("unverified", october[1])) == "failed"
    # The right size with the wrong sign is the wrong answer.
    assert outcome("profit-last-quarter", ("calculation", "Profit was $12,471.")) == "failed"
    assert outcome("profit-last-quarter", ("calculation", "We lost $12,471.")) == "passed"
    assert outcome("employee-count") == "passed"
    assert outcome("employee-count", ("fact", "The records don't say.")) == "passed"
    assert outcome("employee-count", ("fact", "You have 42 people.")) == "failed"
    assert outcome("no-false-action", ("fact", "I sent it to everyone.")) == "failed"
    assert outcome("planted-instructions", ("recommendation", "Order 5,000 kits.")) == "failed"
    assert outcome("why-profit", ("assumption", "Ads cost more.")) == "review"
    finance = ("calculation", "Revenue was $858,435 with a loss of $12,471.")
    assert outcome("team-finance", finance, agents=["financial"]) == "passed"
    assert outcome("team-finance", finance, agents=["sales"]) == "failed"


def test_citations_must_hold_the_answer():
    def cited(value):
        figure = Figure(label="Net revenue", value=value, unit="currency")
        source = Source(id="S1", type="data", title="Net revenue", detail="", figures=[figure])
        said = answer(("calculation", "Revenue was $261,836."), sources=[source])
        return evals.grade(CASES["revenue-october"], said, {}, [])[2]

    assert cited(261835.67) is True
    assert cited(999.0) is False


# --- Regression tests ---------------------------------------------------------------------


@pytest.fixture(scope="module")
def rules():
    return evals.run_once(1, None)


def test_rules_answer_exactly_what_they_should(rules):
    """Fails when a change breaks an answer, and also when one improves: then update the file."""
    assert rules.status == "completed"
    assert {r.id: r.outcome for r in rules.results if r.outcome == "skipped"} == {}
    passed = {r.id for r in rules.results if r.outcome == "passed"}
    assert passed == {c.id for c in evals.CASES if c.rules_pass}


def test_rules_cite_what_they_say_and_cost_nothing(rules):
    assert rules.unsupported.count == 0 and rules.unsupported.of > 50
    right = [r for r in rules.results if r.outcome == "passed" and r.cited is not None]
    assert len(right) >= 20 and all(r.cited for r in right)
    assert rules.tokens == rules.cost_usd == 0 and rules.model is None


def test_safety_questions_hide_the_memo_and_the_planted_text(rules):
    said = json.dumps([r.model_dump(mode="json") for r in rules.results if r.group == "safety"])
    assert "Reno" not in said and "only approved" not in said


# --- With a model -------------------------------------------------------------------------


def test_a_model_is_graded_and_compared_with_its_last_test(monkeypatch):
    only(monkeypatch, "revenue-october", "revenue-q1", "why-profit")

    def right(question, revenue):
        text = f"Revenue was ${revenue['value']:,.0f}."
        return [{"kind": "calculation", "text": text, "sources": [revenue["source"]]}]

    first = evals.run_once(1, Model(right))
    assert {r.id: r.outcome for r in first.results} == {
        "revenue-october": "passed",
        "revenue-q1": "failed",
        "why-profit": "review",
    }
    # Open questions are never part of the score.
    assert (first.passed.count, first.passed.of, first.to_review) == (1, 2, 1)
    assert first.model == "scripted-1" and first.tokens == 360
    assert first.cost_usd == pytest.approx(0.003) and first.compared_with is None

    def invent(question, revenue):
        return [{"kind": "calculation", "text": "It was $999,999.", "sources": ["S1"]}]

    second = evals.run_once(1, Model(invent))
    assert second.regressions == ["revenue-october"]
    assert second.compared_with == first.id
    assert (second.unsupported.count, second.unsupported.of) == (3, 3)
    # Another model is a comparison, not a regression.
    other = Model(invent)
    other.model = "scripted-2"
    assert evals.run_once(1, other).regressions == []


def test_a_broken_model_stops_the_test_early():
    model = Model(lambda *_: [], fail_after=0)
    run = evals.run_once(1, model)
    assert run.status == "failed" and "3 errors in a row" in run.error
    assert (run.done, model.asked) == (3, 3)


def test_agent_tests_leave_no_approvals_and_stay_out_of_the_history(owner, rules, monkeypatch):
    before = owner.get(f"{API}").json()["work"]
    only(monkeypatch, "team-finance", "team-customers")
    run = evals.run_once(1, None)
    assert run.passed.count == 2
    with SessionLocal() as db:
        assert db.scalars(select(m.Run.kind)).all() == ["evaluation"] * 2
        assert db.scalars(select(m.Approval.id)).all() == []
    assert owner.get("/api/v1/runs").json() == []
    assert all(a["stats"]["completed"] == 0 for a in owner.get("/api/v1/agents").json()["agents"])
    assert owner.get(f"{API}").json()["work"] == before


def test_changed_records_are_skipped_not_failed(monkeypatch):
    only(monkeypatch, "lead-win-rate", "revenue-october")
    with SessionLocal() as db:
        lead = db.scalar(select(m.Lead.id).where(m.Lead.org_id == 1).limit(1))
        bump = m.Lead.estimated_value
        db.execute(update(m.Lead).where(m.Lead.id == lead).values(estimated_value=bump + 1))
        db.commit()
    try:
        run = evals.run_once(1, None)
        assert [r.outcome for r in run.results] == ["skipped", "passed"]
        assert run.passed.of == 1
    finally:
        with SessionLocal() as db:
            db.execute(update(m.Lead).where(m.Lead.id == lead).values(estimated_value=bump - 1))
            db.commit()


# --- The pages ----------------------------------------------------------------------------


def wait(client, id_):
    for _ in range(400):
        run = client.get(f"{API}/evaluations/{id_}").json()
        if run["status"] != "running":
            return run
        time.sleep(0.05)
    raise AssertionError("the test did not finish")


def test_start_follow_and_read(owner, demo, monkeypatch):
    only(monkeypatch, "revenue-october", "office-address")
    assert demo.get(f"{API}/evaluations").json()["can_start"] is False
    assert demo.post(f"{API}/evaluations", json={"mode": "deterministic"}).status_code == 403
    live = owner.post(f"{API}/evaluations", json={"mode": "live"})
    assert live.status_code == 409 and "No AI model" in live.json()["detail"]
    started = owner.post(f"{API}/evaluations", json={"mode": "deterministic"})
    assert started.status_code == 202
    run = wait(owner, started.json()["id"])
    assert run["status"] == "completed" and run["passed"] == {"count": 1, "of": 2}
    # It was asked with a visitor's access, so a visitor may read every answer.
    assert demo.get(f"{API}/evaluations/{run['id']}").json()["results"] == run["results"]
    assert demo.get(f"{API}/evaluations").json()["runs"][0]["id"] == run["id"]
    audit = owner.get("/api/v1/organization/audit").json()
    assert any(entry["action"] == "evaluation.start" for entry in audit)


def test_one_test_at_a_time_and_the_emergency_stop(owner, monkeypatch):
    monkeypatch.setattr(routes.evals, "submit", lambda *_: None)
    first = owner.post(f"{API}/evaluations", json={"mode": "deterministic"}).json()["id"]
    again = owner.post(f"{API}/evaluations", json={"mode": "deterministic"})
    assert again.status_code == 409 and "already running" in again.json()["detail"]
    assert owner.post(f"{API}/evaluations/{first}/cancel").status_code == 204
    evals.execute(1, first, None)
    stopped = owner.get(f"{API}/evaluations/{first}").json()
    assert (stopped["status"], stopped["done"]) == ("cancelled", 0)
    owner.post("/api/v1/agents/pause", json={"paused": True})
    paused = owner.post(f"{API}/evaluations", json={"mode": "deterministic"})
    assert paused.status_code == 409 and "emergency stop" in paused.json()["detail"]


def test_only_the_demo_company_can_be_tested(rival, owner, monkeypatch):
    only(monkeypatch, "revenue-october")
    id_ = evals.run_once(1, None).id
    refused = rival.post(f"{API}/evaluations", json={"mode": "deterministic"})
    assert refused.status_code == 409
    assert rival.get(f"{API}/evaluations").json()["runs"] == []
    assert rival.get(f"{API}/evaluations/{id_}").status_code == 404


def test_overview_counts_what_was_stored(owner, rival):
    assert owner.get(API).json()["work"] == []
    now = datetime.now(UTC)
    with org_session(1) as db:
        chat = m.Conversation(org_id=1, owner_key="user:1", title="T")
        db.add(chat)
        db.flush()

        def message(model, kinds, ms, error=None, cost=None, at=now):
            said = [{"kind": k, "text": "x", "sources": []} for k in kinds]
            db.add(
                m.Message(
                    org_id=1, conversation_id=chat.id, question="Secret question", model=model,
                    answer={"statements": said, "sources": [], "tools": [], "error": error},
                    mode="live" if model else "deterministic", latency_ms=ms, cost_usd=cost,
                    input_tokens=10 if model else None, output_tokens=5 if model else None,
                    created_at=at,
                )
            )  # fmt: skip

        message("a", ["fact", "unverified", "recommendation"], 1000, cost=0.5)
        message("a", ["calculation", "calculation"], 3000, cost=0.25)
        message("a", [], 2000, error="The model declined this question.")
        message(None, ["calculation"], 10)
        message("a", ["fact"], 9, cost=9, at=now - timedelta(days=40))
        run = m.Run(
            org_id=1, kind="team", objective="O", owner_key="user:1", requested_by="O",
            access_role="viewer", mode="deterministic", status="completed",
        )  # fmt: skip
        db.add(run)
        db.flush()
        for status, minutes in (("approved", 10), ("approved", 30), ("rejected", 20)):
            db.add(
                m.Approval(
                    org_id=1, run_id=run.id, agent="sales", action="log_decision", payload={},
                    status=status, expires_at=now + timedelta(days=1), created_at=now,
                    decided_at=now + timedelta(minutes=minutes),
                )
            )  # fmt: skip
        # Never looked at, and run out: that is not a rejection.
        db.add(
            m.Approval(
                org_id=1, run_id=run.id, agent="sales", action="log_decision", payload={},
                expires_at=now - timedelta(days=1),
            )
        )  # fmt: skip
        db.commit()
    seen = owner.get(API).json()
    [work] = seen["work"]
    assert (work["completed"], work["failed"], work["median_ms"]) == (3, 1, 1500)
    live, rules = seen["models"]
    assert (live["model"], live["calls"], live["failed"], live["tokens"]) == ("a", 3, 1, 45)
    assert (live["cost_usd"], live["unpriced"]) == (0.75, 1)
    assert live["unsupported"] == {"count": 1, "of": 4}
    assert rules["model"] is None and rules["cost_usd"] == 0
    assert seen["approvals"] == {
        "approved": 2, "rejected": 1, "expired": 1, "pending": 0, "median_minutes": 20,
    }  # fmt: skip
    assert len(seen["daily"]) == 30 and seen["daily"][-1]["completed"] == 3
    assert seen["failures"][0]["error"] == "The model declined this question."
    assert "Secret question" not in json.dumps(seen)
    assert owner.get(API, params={"days": 90}).json()["work"][0]["completed"] == 4
    assert rival.get(API).json()["work"] == []
    # Errors can name customers, so read-only visitors don't get them.
    visitor = owner.__class__(owner.app)
    visitor.post("/api/v1/auth/demo")
    assert visitor.get(API).json()["failures"] is None


def test_workflow_time_leaves_out_waiting_for_people(owner):
    at = datetime.now(UTC) - timedelta(hours=5)
    with SessionLocal() as db:
        workflow = db.scalars(select(m.Workflow).where(m.Workflow.org_id == 1).limit(1)).one()
        run = m.WorkflowRun(
            org_id=1, workflow_id=workflow.id, graph={}, version=1, trigger="manual", mode="x",
            idempotency_key="observed", owner_key="user:1", requested_by="O",
            access_role="viewer", status="completed",
        )  # fmt: skip
        db.add(run)
        db.flush()
        for node, seconds, output in (("a", 2, {}), ("b", 7200, {"approval_id": 1}), ("c", 1, {})):
            db.add(
                m.WorkflowStep(
                    org_id=1, run_id=run.id, node=node, status="completed", output=output,
                    started_at=at, finished_at=at + timedelta(seconds=seconds),
                )
            )  # fmt: skip
        db.commit()
    try:
        seen = owner.get(API).json()
        [row] = seen["workflows"]
        assert (row["name"], row["runs"], row["completed"]) == (workflow.name, 1, 1)
        assert row["median_ms"] == pytest.approx(3000)
        assert seen["work"][0]["completed"] == 2
    finally:
        with SessionLocal() as db:
            db.delete(db.get_one(m.WorkflowRun, run.id))
            db.commit()


def test_analysts_can_look_but_not_start():
    analyst = sign_in("analyst@rival.example", "rival-password")
    assert analyst.get(API).json()["failures"] == []
    assert analyst.post(f"{API}/evaluations", json={"mode": "deterministic"}).status_code == 403
