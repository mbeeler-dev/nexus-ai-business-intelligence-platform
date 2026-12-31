import json
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import func, select, text

from app import models as m
from app.ai.providers import ToolCall
from app.ai.tools import Toolbox
from app.db import SessionLocal
from app.schemas import Period
from app.services import classifier, metrics, predictions
from app.services.forecast import NotEnoughHistory

APEX = 1


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session
        session.rollback()


def test_churn_inputs_never_see_past_the_cutoff(db):
    cutoff = date(2026, 6, 1)
    before = predictions.customers_on(db, APEX, cutoff)
    customer = int(before[before["lost"]].iloc[0]["id"])
    db.add(
        m.Order(
            org_id=APEX, customer_id=customer, channel="Direct", status="completed",
            order_date=cutoff + timedelta(days=1), subtotal=9999, discount=0, refund_amount=0,
            delivery_days=30,
        )
    )  # fmt: skip
    db.flush()
    after = predictions.customers_on(db, APEX, cutoff)
    # A later order changes the answer and nothing else.
    pd.testing.assert_frame_equal(before.drop(columns="lost"), after.drop(columns="lost"))
    assert not after.set_index("id").loc[customer, "lost"]


def test_a_parcel_still_on_its_way_says_nothing_about_delivery(db):
    cutoff = date(2026, 6, 1)
    row = predictions.customers_on(db, APEX, cutoff).iloc[0]
    db.add(
        m.Order(
            org_id=APEX, customer_id=int(row["id"]), channel="Direct", status="completed",
            order_date=cutoff - timedelta(days=3), subtotal=10, discount=0, refund_amount=0,
            delivery_days=25,
        )
    )  # fmt: skip
    db.flush()
    after = predictions.customers_on(db, APEX, cutoff).iloc[0]
    assert after["orders"] == row["orders"] + 1
    assert after["slowest"] == row["slowest"]


def test_the_test_period_comes_after_everything_learned(db):
    for kind in ("churn", "leads"):
        result = predictions.describe(db, APEX, kind).classifier
        # Training answers were settled 90 days after the last training date.
        settled = result.trained_on.end + timedelta(days=predictions.OUTCOME)
        assert settled <= result.tested_on.start, kind


@pytest.mark.parametrize("kind", ["churn", "leads"])
def test_the_model_in_use_beats_the_simple_rule(demo, kind):
    body = demo.get(f"/api/v1/models/{kind}").json()
    result = body["classifier"]
    by_name = {c["name"]: c for c in result["candidates"]}
    model = by_name["Logistic regression"]
    assert body["in_use"] and result["passed"] and result["gain_low"] > 0
    assert model["auc"] > by_name["Simple rule"]["auc"] > 0.6
    assert model["brier"] < by_name["Same chance for everyone"]["brier"]
    # The dataset is built from random draws, so a near-perfect score would mean a leak.
    assert model["auc"] < 0.85
    for group in result["calibration"]:
        assert group["predicted"] == pytest.approx(group["actual"], abs=0.1)


def _rows(signal: float, n: int = 1500):
    rng = np.random.default_rng(3)
    x = pd.DataFrame({"a": rng.normal(size=n), "b": rng.normal(size=n)})
    y = (rng.random(n) < 1 / (1 + np.exp(-signal * x["a"].to_numpy()))).astype(float)
    return (x[: n // 2], y[: n // 2]), (x[n // 2 :], y[n // 2 :])


def test_a_model_without_signal_is_turned_down():
    period = Period(start=date(2026, 1, 1), end=date(2026, 1, 2))
    options = {"rule": ("b", "Goes by b"), "trained_on": period, "tested_on": period}
    assert not classifier.evaluate(*_rows(0.0), **options).passed
    good = classifier.evaluate(*_rows(2.0), **options)
    assert good.passed
    assert good.importance[0].label == "a"


def test_an_explanation_adds_up_to_the_prediction():
    (x, y), _ = _rows(1.0)
    params = json.loads(json.dumps(classifier.fit(x, y)))  # Stored as plain numbers.
    drivers = classifier.explain(params, x, {"a": x["a"], "b": x["b"]})
    p = classifier.predict(params, x)
    for i in range(5):
        log_odds = params["intercept"] + sum(d.effect for d in drivers[i])
        assert 1 / (1 + np.exp(-log_odds)) == pytest.approx(p[i])


def test_training_adds_a_version_and_is_audited(owner, demo):
    before = demo.get("/api/v1/models/leads").json()["versions"]
    response = owner.post("/api/v1/models/leads/train")
    assert response.status_code == 201
    versions = response.json()["versions"]
    assert versions[0]["version"] == before[0]["version"] + 1
    assert versions[0]["trained_by"] == "Workspace Owner"
    assert [v["status"] for v in versions].count("active") == 1
    entry = owner.get("/api/v1/organization/audit").json()[0]
    assert entry["action"] == "model.train"
    assert entry["detail"]["version"] == versions[0]["version"]


def test_a_failed_version_is_kept_but_never_used(db, monkeypatch):
    original = predictions.TRAINERS["leads"]
    active = predictions._active(db, APEX, "leads").version

    def worse(*args):
        params, evaluation = original(*args)
        return params, evaluation.model_copy(update={"passed": False})

    monkeypatch.setitem(predictions.TRAINERS, "leads", worse)
    version = predictions.train(db, APEX, "leads")
    assert version.status == "rejected"
    assert predictions._active(db, APEX, "leads").version == active
    assert predictions.describe(db, APEX, "leads").shown_version == active


def test_viewers_cannot_train(demo, owner):
    assert demo.post("/api/v1/models/churn/train").status_code == 403
    assert owner.post("/api/v1/models/nonsense/train").status_code == 422


def test_an_organization_never_sees_another_ones_models(rival):
    assert rival.get("/api/v1/models/churn").json()["versions"] == []
    for path in ("sales/leads", "customers/churn", "customers/segments"):
        response = rival.get(f"/api/v1/{path}")
        assert response.status_code == 409, path
        assert "not been trained" in response.json()["detail"]
    response = rival.post("/api/v1/models/churn/train")
    assert response.status_code == 409
    assert "15 months" in response.json()["detail"]
    for kind in ("leads", "segments"):
        assert rival.post(f"/api/v1/models/{kind}/train").status_code == 409


def test_scores_cover_every_open_lead(demo, frames):
    rows = demo.get("/api/v1/sales/leads").json()["rows"]
    assert len(rows) == (frames["leads"]["status"] == "open").sum()
    chances = [r["probability"] for r in rows]
    assert chances == sorted(chances, reverse=True)
    assert all(len(r["drivers"]) == 3 for r in rows)


def test_churn_list_is_ordered_by_spend_at_risk(demo):
    body = demo.get("/api/v1/customers/churn").json()
    risks = [r["spend_at_risk"] for r in body["rows"]]
    assert risks == sorted(risks, reverse=True)
    assert 0 < body["expected_lost"] < body["customers"]
    # Nobody told the model which delivery time drives customers away in this dataset.
    assert body["late_after"] == 6


def test_segments_account_for_every_buyer(demo, db):
    rows = demo.get("/api/v1/customers/segments").json()["rows"]
    buyers = db.scalar(
        select(func.count(func.distinct(m.Order.customer_id))).where(
            m.Order.org_id == APEX, m.Order.status != "cancelled"
        )
    )
    assert sum(r["customers"] for r in rows) == buyers
    assert sum(r["spend_share"] for r in rows) == pytest.approx(1)
    assert len({r["name"] for r in rows}) == len(rows)


def test_the_churn_tool_keeps_customer_names_out(db):
    box = Toolbox(db, APEX, "owner")
    content = box.run(ToolCall("1", "get_churn_risk", {})).content
    names = {r.name for r in predictions.churn(db, APEX, limit=10).rows}
    assert "customer_id" in content
    assert not any(name in content for name in names)


def test_too_little_history_is_said_plainly(db):
    history = metrics.history(db, APEX)
    short = Period(start=history.end - timedelta(days=200), end=history.end)
    with pytest.raises(NotEnoughHistory):
        predictions._train_churn(db, APEX, short)


def test_the_database_allows_one_active_version(db):
    row = predictions._active(db, APEX, "churn")
    with pytest.raises(Exception, match="uq_model_versions_active"):
        db.execute(
            text(
                "insert into model_versions (org_id, kind, version, status, params, evaluation,"
                " data_through, trained_by) select org_id, kind, 999, status, params, evaluation,"
                " data_through, trained_by from model_versions where id = :id"
            ),
            {"id": row.id},
        )
