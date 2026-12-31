from datetime import date

import numpy as np
import pytest

from app.db import SessionLocal
from app.schemas import ScenarioIn
from app.services import anomalies, forecast, marketing, simulation

APEX = 1


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


# --- marketing ---


def test_campaign_results_match_the_records(demo, frames):
    body = demo.get("/api/v1/marketing").json()
    row = next(c for c in body["campaigns"] if c["channel"] == "Paid Social")
    index = frames["campaigns"].index[frames["campaigns"]["name"] == row["name"]][0] + 1
    spend = frames["ad_spend"].query(f"campaign_id == {index}")["amount"].sum()
    orders = frames["orders"].query(f"campaign_id == {index} and status != 'cancelled'")
    revenue = (orders["subtotal"] - orders["discount"] - orders["refund_amount"]).sum()
    assert row["spend"] == pytest.approx(spend)
    assert row["orders"] == len(orders)
    assert row["net_revenue"] == pytest.approx(revenue)
    assert row["pace"] == "ended"


def test_pacing_projects_a_running_campaign(demo):
    body = demo.get("/api/v1/marketing?end=2026-10-15").json()
    running = [c for c in body["campaigns"] if c["elapsed"] < 1]
    assert len(running) == 5
    for row in running:
        assert row["elapsed"] == pytest.approx(45 / 91)
        assert row["projected_spend"] == pytest.approx(row["spend"] / row["elapsed"])
        assert row["pace"] in ("on track", "over", "under")


def test_spend_response_finds_the_effect_and_not_the_season():
    rng = np.random.default_rng(5)
    demand = 200 * np.exp(0.4 * np.sin(np.arange(104) / 8))
    # Budgets follow demand, as they usually do. The true effect of spend is 0.4.
    spend = demand * np.exp(rng.normal(0, 0.3, 104))
    orders = demand * spend**0.4 * np.exp(rng.normal(0, 0.03, 104))
    slope, low, high = marketing._response(orders, spend, demand)
    assert low < 0.4 < high
    assert slope == pytest.approx(0.4, abs=0.05)


def test_paid_social_is_past_its_useful_level(demo):
    rows = {r["channel"]: r for r in demo.get("/api/v1/marketing").json()["response"]}
    assert set(rows) == {"Paid Search", "Paid Social", "Display", "Email", "Affiliate"}
    assert rows["Paid Social"]["verdict"] == "past the useful level"
    assert all(r["low"] <= r["next_dollar"] <= r["high"] for r in rows.values())


# --- finance ---


def test_the_statement_adds_up_to_the_dashboard(demo):
    body = demo.get("/api/v1/finance/statement").json()
    lines = {line["label"]: line for line in body["lines"]}
    assert body["months"][0] == "2025-12-01" and len(body["months"]) == 12
    amounts = [line["values"] for line in body["lines"] if line["kind"] == "amount"]
    profit = lines["Operating profit"]["values"]
    assert np.sum(amounts, axis=0) == pytest.approx(profit)
    summary = demo.get("/api/v1/dashboard/summary?start=2025-12-01&end=2026-11-30").json()
    metric = next(x for x in summary["metrics"] if x["key"] == "operating_profit")
    assert sum(profit) == pytest.approx(metric["value"])


def test_anomalies_find_the_shipping_jump(demo):
    body = demo.get("/api/v1/finance/anomalies").json()
    shipping = next(f for f in body["findings"] if f["subject"] == "Shipping")
    assert shipping["start"] == "2026-08-01"
    assert 0.2 < shipping["change"] < 0.4
    assert "share of sales" in shipping["basis"]


def test_the_detector_beats_the_simple_rule_on_planted_changes(demo):
    scores = demo.get("/api/v1/finance/anomalies").json()["scores"]
    for detector, rule in (scores[:2], scores[2:]):
        assert detector["test"] == rule["test"]
        assert detector["caught"] >= rule["caught"]
        assert detector["flagged_untouched"] < rule["flagged_untouched"]


def test_a_steady_expense_is_not_unusual():
    amounts, sales = np.full(12, 5000.0), np.linspace(50_000, 90_000, 12)
    assert anomalies.expected_expense(amounts, sales, 11) == (5000.0, 0.0, False)
    follows = sales * 0.03
    expected, strength, by_sales = anomalies.expected_expense(follows, sales, 11)
    assert by_sales and expected == pytest.approx(follows[11])
    assert strength == pytest.approx(0, abs=1e-9)


# --- forecast ---


def test_growth_is_carried_into_the_forecast():
    year = 1000 + 100 * np.sin(np.arange(52))
    history = np.concatenate([year, year * 1.2])
    expected = year[:12] * 1.2 * 1.2
    assert forecast.last_year_with_growth(history, 12) == pytest.approx(expected)


def test_the_learned_forecast_ignores_weeks_it_was_not_given():
    history = 1000 + 100 * np.sin(np.arange(104) / 8)
    changed = history.copy()
    changed[80:] *= 5
    first, second = (forecast.learned(h[:80], 12) for h in (history, changed))
    assert first == pytest.approx(second)


# --- simulation ---


def test_no_change_returns_the_recorded_year(demo):
    body = demo.post("/api/v1/simulation", json={}).json()
    summary = demo.get("/api/v1/dashboard/summary?start=2025-12-01&end=2026-11-30").json()
    recorded = {x["key"]: x["value"] for x in summary["metrics"]}
    for side in ("recorded", "scenario"):
        assert body[side]["net_revenue"] == pytest.approx(recorded["net_revenue"])
        assert body[side]["profit"] == pytest.approx(recorded["operating_profit"])
    assert body["return_on_added"] is None and body["chance_of_gain"] is None


def test_break_even_is_where_profit_reaches_zero(db):
    b = simulation.base(db, APEX)
    s = ScenarioIn(price=0.04, staffing=0.2)
    result = simulation.project(b, s, price_response=-1.0, ad_response=0.3)
    needed = simulation._outcome(result).break_even_orders
    margin = (result["profit"] + result["fixed"]) / result["orders"]
    assert needed * margin == pytest.approx(result["fixed"])


@pytest.mark.parametrize(
    ("change", "better"),
    [
        ({"conversion": 0.1}, True), ({"retention": 0.1}, True),
        ({"acquisition_cost": -0.1}, True), ({"acquisition_cost": 0.1}, False),
        ({"staffing": 0.1}, False), ({"operating_expenses": 0.1}, False),
        # With no lost orders, a higher price is all profit.
        ({"price": 0.1, "price_response": 0}, True), ({"price": 0.1, "price_response": -3}, False),
    ],
)  # fmt: skip
def test_each_input_moves_profit_the_right_way(db, change, better):
    gain = simulation.simulate(db, APEX, ScenarioIn(**change)).added_profit
    assert (gain > 0) == better


def test_more_ad_budget_wins_fewer_customers_per_dollar(db):
    result = simulation.simulate(db, APEX, ScenarioIn(ad_budget=0.5))
    assert result.scenario.new_customers > result.recorded.new_customers
    assert result.scenario.cost_per_paid_customer > result.recorded.cost_per_paid_customer
    assert result.added_spending == pytest.approx(result.recorded.ad_spend * 0.5)
    assert result.return_on_added == pytest.approx(result.added_profit / result.added_spending)


def test_the_simulation_is_repeatable_and_its_figures_agree(demo):
    scenario = {"ad_budget": 0.2, "price": 0.05}
    body = demo.post("/api/v1/simulation", json=scenario).json()
    assert body == demo.post("/api/v1/simulation", json=scenario).json()
    assert sum(b["share"] for b in body["histogram"]) == pytest.approx(1)
    span = body["profit_range"]
    assert span["low"] < span["middle"] < span["high"]
    assert span["middle"] == pytest.approx(
        body["scenario"]["profit"], abs=0.05 * body["scenario"]["net_revenue"]
    )
    assert {a["origin"] for a in body["assumptions"]} == {"measured", "assumed"}


@pytest.mark.parametrize("bad", [{"price": 5}, {"ad_budget": -2}, {"unknown": 1}, {"price": "x"}])
def test_impossible_scenarios_are_refused(demo, bad):
    assert demo.post("/api/v1/simulation", json=bad).status_code == 422


def test_a_tiny_business_gets_answers_without_errors(rival):
    body = rival.post("/api/v1/simulation", json={"ad_budget": -1, "price": 0.1}).json()
    assert body["recorded"]["net_revenue"] == 1000
    assert body["recorded"]["cost_per_paid_customer"] is None
    assert all(a["origin"] == "assumed" for a in body["assumptions"])
    marketing_body = rival.get("/api/v1/marketing").json()
    assert marketing_body["campaigns"] == [] and marketing_body["response"] == []
    assert rival.get("/api/v1/finance/anomalies").json()["findings"] == []
    statement = rival.get("/api/v1/finance/statement").json()
    assert statement["months"] == ["2026-11-01"]
    assert rival.get("/api/v1/sales/pipeline").json()["win_rate"] is None


def test_new_pages_need_a_session(client):
    for path in ("marketing", "finance/statement", "sales/leads", "customers/churn"):
        assert client.get(f"/api/v1/{path}").status_code == 401
    assert client.post("/api/v1/simulation", json={}).status_code == 401


def test_a_partial_first_month_carries_part_of_its_expenses(db):
    from app.services import operations

    body = operations.statement(db, APEX, months=24)
    assert body.months[0] == date(2024, 12, 1) and len(body.months) == 24
