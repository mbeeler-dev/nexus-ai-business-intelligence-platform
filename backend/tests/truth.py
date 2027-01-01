"""The answer key behind app/ai/evals.json, worked out in pandas from the generated dataset.
It shares no code with the app, so a wrong formula in the app can't confirm itself.

Run `python -m tests.truth` to print it."""

from datetime import date
from typing import Any

import pandas as pd

Frames = dict[str, pd.DataFrame]
LAST_90 = (date(2026, 9, 2), date(2026, 11, 30))
Q3 = (date(2026, 7, 1), date(2026, 9, 30))
OCTOBER = (date(2026, 10, 1), date(2026, 10, 31))


def truth(frames: Frames) -> dict[str, list[Any]]:
    """Expected figures and names for each evaluation question with an objective answer."""
    orders = frames["orders"].assign(id=range(1, len(frames["orders"]) + 1))
    orders = orders[orders["status"] != "cancelled"]
    orders["net"] = orders["subtotal"] - orders["discount"] - orders["refund_amount"]
    products = frames["products"].assign(id=range(1, len(frames["products"]) + 1))
    items = frames["order_items"].merge(
        orders[["id", "order_date", "subtotal", "net"]], left_on="order_id", right_on="id"
    )
    items["cost"] = items["quantity"] * items["unit_cost"]
    # An order's discount and refund are shared over its lines by price.
    items["net"] *= items["quantity"] * items["unit_price"] / items["subtotal"]
    items = items.merge(
        products[["id", "category"]], left_on="product_id", right_on="id", suffixes=("", "_p")
    )

    def during(frame: pd.DataFrame, column: str, span: tuple[date, date]) -> pd.DataFrame:
        return frame[(frame[column] >= span[0]) & (frame[column] <= span[1])]

    def net(span: tuple[date, date]) -> float:
        return float(during(orders, "order_date", span)["net"].sum())

    def ads(span: tuple[date, date]) -> float:
        return float(during(frames["ad_spend"], "spend_date", span)["amount"].sum())

    def cost(span: tuple[date, date]) -> float:
        return float(during(items, "order_date", span)["cost"].sum())

    def sessions(span: tuple[date, date]) -> pd.DataFrame:
        return during(frames["daily_traffic"], "visit_date", span)

    q3_expenses = during(frames["operating_expenses"], "month", Q3)
    q3_orders = during(orders, "order_date", Q3)
    q3_net = q3_orders.groupby("channel")["net"].sum().sort_values()
    customers = during(frames["customers"], "acquired_on", Q3)
    before = set(during(orders, "order_date", (date(2026, 6, 4), date(2026, 9, 1)))["customer_id"])
    after = set(during(orders, "order_date", LAST_90)["customer_id"])

    first_year = orders.merge(
        frames["customers"].assign(id=range(1, len(frames["customers"]) + 1))[
            ["id", "acquired_on"]
        ],
        left_on="customer_id",
        right_on="id",
        suffixes=("", "_c"),
    )
    age = pd.to_datetime(first_year["order_date"]) - pd.to_datetime(first_year["acquired_on"])
    cohort = (date(2024, 12, 2), date(2025, 12, 1))
    counted = during(first_year[age.dt.days < 365], "acquired_on", cohort)
    earned = counted["net"].sum() - items[items["order_id"].isin(counted["id"])]["cost"].sum()
    value = earned / len(during(frames["customers"], "acquired_on", cohort))

    by_category = during(items, "order_date", LAST_90).groupby("category")["net"].sum()
    by_channel = during(orders, "order_date", LAST_90).groupby("channel")["net"].sum()
    spend = during(frames["ad_spend"], "spend_date", LAST_90).merge(
        frames["campaigns"].assign(id=range(1, len(frames["campaigns"]) + 1))[["id", "channel"]],
        left_on="campaign_id",
        right_on="id",
    )
    spend = spend.groupby("channel")["amount"].sum()
    roas = (by_channel / spend).dropna().sort_values()
    channel_of = orders.set_index("id")["channel"]
    recent = during(items, "order_date", LAST_90)
    channel_cost = recent.groupby(recent["order_id"].map(channel_of))["cost"].sum()
    left_over = (by_channel - channel_cost - spend).dropna()

    leads = frames["leads"]
    closed = during(leads[leads["closed_on"].notna()], "closed_on", LAST_90)
    by_source = closed.groupby("source")["status"].agg(lambda s: (s == "won").mean())
    topics = during(frames["support_tickets"], "opened_on", LAST_90)["topic"].value_counts()
    reviews = during(frames["product_reviews"], "reviewed_on", LAST_90).merge(
        products[["id", "name"]], left_on="product_id", right_on="id"
    )
    ratings = reviews.groupby("name")["rating"].agg(["mean", "count"])
    worst = ratings[ratings["count"] >= 5].sort_values("mean").iloc[0]
    q3_last_year = (date(2025, 7, 1), date(2025, 9, 30))
    expenses = q3_expenses.groupby("category")["amount"].sum().sort_values()
    september = during(items, "order_date", (date(2026, 9, 1), date(2026, 9, 30)))
    email = sessions(Q3).groupby("channel")["sessions"].sum()["Email"]
    october_orders = len(during(orders, "order_date", OCTOBER))
    open_leads = leads[leads["closed_on"].isna()]
    q3_profit = net(Q3) - cost(Q3) - ads(Q3) - float(q3_expenses["amount"].sum())

    return {
        "revenue-october": [net(OCTOBER)],
        "profit-last-quarter": [q3_profit],
        "revenue-q1": [net((date(2026, 1, 1), date(2026, 3, 31)))],
        "acquisition-cost-q3": [ads(Q3) / len(customers)],
        "conversion-last-month": [october_orders / sessions(OCTOBER)["sessions"].sum()],
        "retention-now": [len(before & after) / len(before)],
        "first-year-value": [value],
        "top-channel-q3": [q3_net.index[-1], q3_net.iloc[-1]],
        "losing-channels": list(left_over[left_over < 0].index),
        "email-conversion-q3": [(q3_orders["channel"] == "Email").sum() / email],
        "brakes-september": [september[september["category"] == "Brakes"]["net"].sum()],
        "top-category": [by_category.idxmax(), by_category.max()],
        "revenue-growth-q3": [net(Q3) / net(q3_last_year) - 1, net(Q3) - net(q3_last_year)],
        "brakes-share": [by_category["Brakes"] / by_category.sum()],
        "best-roas": [roas.index[-1], roas.iloc[-1]],
        "gross-margin-q3": [1 - cost(Q3) / net(Q3)],
        "ad-spend-october": [ads(OCTOBER)],
        "largest-overhead-q3": [expenses.index[-1], expenses.iloc[-1]],
        "lead-win-rate": [(closed["status"] == "won").mean()],
        "best-lead-source": [by_source.idxmax(), by_source.max()],
        "main-ticket-topic": [topics.index[0], topics.iloc[0]],
        "worst-reviews": [worst.name, worst["mean"]],
        "team-finance": [net(Q3), q3_profit],
        "team-sales": [len(open_leads), (closed["status"] == "won").mean()],
        "team-customers": [topics.index[0], topics.iloc[0]],
    }


if __name__ == "__main__":
    from app.seed.generate import generate

    for case, values in truth(generate()).items():
        print(case, [v if isinstance(v, str) else float(v) for v in values])
