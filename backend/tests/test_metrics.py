"""Expected values are recomputed in pandas from the generated frames, never copied from the API."""

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

API = "/api/v1/dashboard"
START, END = date(2026, 9, 2), date(2026, 11, 30)
RANGE = {"start": str(START), "end": str(END)}


def within(frame, column, start=START, end=END):
    return frame[(frame[column] >= start) & (frame[column] <= end)]


@pytest.fixture(scope="session")
def expected(frames):
    orders = frames["orders"].assign(id=range(1, 30_001))
    orders = within(orders[orders["status"] != "cancelled"], "order_date")
    items = frames["order_items"]
    items = items[items["order_id"].isin(orders["id"])]
    net = (orders["subtotal"] - orders["discount"] - orders["refund_amount"]).sum()
    cogs = (items["quantity"] * items["unit_cost"]).sum()
    ads = within(frames["ad_spend"], "spend_date")["amount"].sum()
    opex = frames["operating_expenses"].groupby("month")["amount"].sum()
    # 29 of September's 30 days, all of October and November.
    opex = opex[date(2026, 9, 1)] * 29 / 30 + opex[date(2026, 10, 1)] + opex[date(2026, 11, 1)]
    return {"orders": orders, "net": net, "ads": ads, "profit": net - cogs - ads - opex}


@pytest.fixture
def summary(demo):
    body = demo.get(f"{API}/summary", params=RANGE).json()
    return body | {"metrics": {metric["key"]: metric for metric in body["metrics"]}}


def test_revenue_and_profit(summary, expected):
    assert summary["metrics"]["net_revenue"]["value"] == pytest.approx(expected["net"], abs=0.01)
    assert summary["metrics"]["operating_profit"]["value"] == pytest.approx(
        expected["profit"], abs=0.01
    )


def test_acquisition_cost_and_conversion(summary, expected, frames):
    new = len(within(frames["customers"], "acquired_on"))
    sessions = within(frames["daily_traffic"], "visit_date")["sessions"].sum()
    metrics = summary["metrics"]
    assert metrics["cac"]["value"] == pytest.approx(expected["ads"] / new)
    assert metrics["conversion_rate"]["value"] == pytest.approx(len(expected["orders"]) / sessions)


def test_retention(summary, frames):
    orders = frames["orders"][frames["orders"]["status"] != "cancelled"]
    split = END - timedelta(days=90)
    before = set(within(orders, "order_date", split - timedelta(days=89), split)["customer_id"])
    after = set(within(orders, "order_date", split + timedelta(days=1), END)["customer_id"])
    assert summary["metrics"]["retention_rate"]["value"] == pytest.approx(
        len(before & after) / len(before)
    )


def test_customer_value(summary, frames):
    items, orders = frames["order_items"], frames["orders"]
    cogs = (items["quantity"] * items["unit_cost"]).groupby(items["order_id"]).sum().to_numpy()
    profit = orders["subtotal"] - orders["discount"] - orders["refund_amount"] - cogs
    acquired = pd.to_datetime(frames["customers"]["acquired_on"])
    cohort = acquired[(acquired >= "2024-12-02") & (acquired <= "2025-12-01")]
    order_acquired = acquired.to_numpy()[orders["customer_id"] - 1]
    age = pd.to_datetime(orders["order_date"]).to_numpy() - order_acquired
    counted = (
        (orders["status"] != "cancelled")
        & (orders["customer_id"] - 1).isin(cohort.index)
        & (age < np.timedelta64(365, "D"))
    )
    assert summary["metrics"]["ltv"]["value"] == pytest.approx(profit[counted].sum() / len(cohort))


def test_metric_inputs_reproduce_the_value(summary):
    gross, discounts, refunds = (i["value"] for i in summary["metrics"]["net_revenue"]["inputs"])
    revenue = summary["metrics"]["net_revenue"]["value"]
    assert gross - discounts - refunds == pytest.approx(revenue, abs=0.02)
    net, cogs, ads, opex = (i["value"] for i in summary["metrics"]["operating_profit"]["inputs"])
    profit = summary["metrics"]["operating_profit"]["value"]
    assert net - cogs - ads - opex == pytest.approx(profit, abs=0.03)
    for key in ("cac", "ltv", "conversion_rate"):
        metric = summary["metrics"][key]
        top, bottom = (i["value"] for i in metric["inputs"])
        assert top / bottom == pytest.approx(metric["value"], rel=1e-4)


def test_charts_and_breakdowns_add_up_to_the_headline(demo, summary):
    revenue = summary["metrics"]["net_revenue"]["value"]
    points = demo.get(f"{API}/series", params=RANGE).json()["points"]
    assert sum(p["net_revenue"] for p in points) == pytest.approx(revenue, abs=0.1)
    assert points[0]["partial"] and not points[-1]["partial"]
    split = demo.get(f"{API}/breakdown", params=RANGE).json()
    assert sum(r["net_revenue"] for r in split["channels"]) == pytest.approx(revenue, abs=0.1)
    assert sum(r["net_revenue"] for r in split["categories"]) == pytest.approx(revenue, abs=0.1)


def test_missing_history_is_reported_not_invented(demo):
    early = {"start": "2024-12-01", "end": "2025-01-31"}
    body = demo.get(f"{API}/summary", params=early).json()
    assert body["comparison_period"] is None
    metrics = {m["key"]: m for m in body["metrics"]}
    for key in ("ltv", "retention_rate"):
        assert metrics[key]["value"] is None
        assert metrics[key]["unavailable_reason"]


def test_ranges_outside_the_data(demo):
    clamped = demo.get(f"{API}/summary", params={"start": "2026-11-01", "end": "2030-01-01"})
    assert clamped.json()["period"]["end"] == "2026-11-30"
    assert demo.get(f"{API}/summary", params={"start": "2030-01-01"}).status_code == 422
    assert demo.get(f"{API}/summary", params={"start": "soon"}).status_code == 422


def test_insights_find_the_planted_problems(demo):
    found = {i["id"] for i in demo.get(f"{API}/insights").json()["insights"]}
    assert {
        "channel-loss-Paid Social",
        "category-Car Audio",
        "delivery-slower",
        "stock-cover",
    } <= found
    assert any(i.startswith("refunds-LumaForge") for i in found)
    # Before the problems start, the same rules stay quiet about them.
    early = demo.get(f"{API}/insights", params={"end": "2025-12-15"}).json()["insights"]
    assert not {"delivery-slower", "stock-cover"} & {i["id"] for i in early}
