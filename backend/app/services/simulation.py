"""Business scenarios: what the last year would have looked like with different decisions.

Every projection starts from recorded figures. With no change and no uncertainty the formulas
return the recorded year exactly, which the tests check.
"""

import re
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import numpy as np
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas import (
    Assumption,
    HistogramBin,
    Outcome,
    Period,
    ScenarioIn,
    Sensitivity,
    SimulationOut,
    UncertainRange,
)
from app.services import metrics

YEAR = 365
DRAWS = 5000
STEP = 0.1
STAFF = re.compile(r"payroll|staff|wage|salar", re.IGNORECASE)
LEVERS = {
    "ad_budget": "Advertising budget",
    "price": "Prices",
    "conversion": "Conversion rate",
    "staffing": "Staffing expenses",
    "acquisition_cost": "Acquisition cost",
    "retention": "Repeat orders",
    "operating_expenses": "Other operating expenses",
}
# One number, or one per simulated draw.
type Number = Any


@dataclass(frozen=True)
class Base:
    """One recorded year (or all of a shorter history)."""

    period: Period
    orders: float
    revenue: float
    cogs: float
    ads: float
    staffing: float
    sales_linked: float
    fixed: float
    paid_new: float
    free_new: float
    # Orders after the first one, by customers won in the period and by earlier customers.
    repeat_new: float
    repeat_old: float

    @property
    def profit(self) -> float:
        costs = self.cogs + self.ads + self.staffing + self.sales_linked + self.fixed
        return self.revenue - costs


def base(db: Session, org_id: int) -> Base:
    available = metrics.history(db, org_id)
    start = max(available.start, available.end - timedelta(days=YEAR - 1))
    period = Period(start=start, end=available.end)
    totals = metrics.total(metrics.ledger(db, org_id, period))
    params = {"org": org_id, "start": period.start, "end": period.end}
    paid, free, repeat_new = db.execute(
        text("""
        with new as (
            select id, acquired_on, acquisition_channel in (
                select channel from campaigns where org_id = :org
            ) as paid
            from customers where org_id = :org and acquired_on between :start and :end
        )
        select (select count(*) from new where paid), (select count(*) from new where not paid),
               (select count(*) from orders o join new on new.id = o.customer_id
                where o.org_id = :org and o.status <> 'cancelled'
                  and o.order_date between :start and :end)
        """),
        params,
    ).one()
    new = paid + free
    # An expense is linked to sales when its share of sales is steadier than its amount.
    expenses = db.execute(
        text("""
        with days as (
            select e.category, e.amount, coalesce(s.sales, 0) as sales,
                   e.amount * greatest(0, least(e.month + interval '1 month - 1 day', :end)::date
                       - greatest(e.month, cast(:start as date)) + 1)
                     / extract(day from e.month + interval '1 month - 1 day') as counted
            from operating_expenses e left join (
                select date_trunc('month', order_date)::date as month,
                       sum(subtotal - discount) as sales
                from orders where org_id = :org and status <> 'cancelled' group by 1
            ) s on s.month = e.month
            where e.org_id = :org
              and e.month between date_trunc('month', cast(:start as date)) and :end
        )
        select category, sum(counted)::float8,
               coalesce(stddev(amount / nullif(sales, 0))
                          / nullif(avg(amount / nullif(sales, 0)), 0)
                        < stddev(amount) / nullif(avg(amount), 0), false)
        from days group by 1
        """),
        params,
    ).all()
    staffing = sum(amount for name, amount, _ in expenses if STAFF.search(name))
    linked = sum(amount for name, amount, follows in expenses if follows and not STAFF.search(name))
    repeat = max(totals.orders - new, 0)
    return Base(
        period=period,
        orders=totals.orders,
        revenue=totals.net_revenue,
        cogs=totals.cogs,
        ads=totals.ad_spend,
        staffing=staffing,
        sales_linked=linked,
        fixed=totals.opex - staffing - linked,
        paid_new=paid,
        free_new=free,
        repeat_new=min(max(repeat_new - new, 0), repeat),
        repeat_old=repeat - min(max(repeat_new - new, 0), repeat),
    )


def project(
    b: Base,
    s: ScenarioIn,
    *,
    price_response: Number,
    ad_response: Number,
    demand: Number = 1.0,
    repeat: Number = 1.0,
    goods_cost: Number = 1.0,
) -> dict[str, Number]:
    buying = (1 + s.price) ** price_response * (1 + s.conversion) * demand
    paid = b.paid_new * (1 + s.ad_budget) ** ad_response / (1 + s.acquisition_cost) * buying
    new = paid + b.free_new * buying
    base_new = b.paid_new + b.free_new
    # New customers repeat as often as last year's new customers did.
    again = b.repeat_old * buying + b.repeat_new * (new / base_new if base_new else 0.0)
    # Any order the records count as neither (no customers won) moves with buying.
    first = new if base_new else 0.0
    orders = first + again * (1 + s.retention) * repeat
    revenue = orders * (b.revenue / b.orders) * (1 + s.price)
    cogs = orders * (b.cogs / b.orders) * goods_cost
    ads = b.ads * (1 + s.ad_budget)
    staffing = b.staffing * (1 + s.staffing)
    linked_share = b.sales_linked / b.revenue if b.revenue > 0 else 0.0
    linked = revenue * linked_share * (1 + s.operating_expenses)
    fixed = b.fixed * (1 + s.operating_expenses)
    return {
        "orders": orders,
        "paid_new": paid,
        "new_customers": new,
        "revenue": revenue,
        "cogs": cogs,
        "ads": ads,
        "staffing": staffing,
        "other": linked + fixed,
        "fixed": ads + staffing + fixed,
        "profit": revenue - cogs - ads - staffing - linked - fixed,
    }


def _outcome(result: dict[str, Number]) -> Outcome:
    orders, revenue = float(result["orders"]), float(result["revenue"])
    fixed = float(result["fixed"])
    # What each order leaves after the costs that grow with it.
    margin = (float(result["profit"]) + fixed) / orders if orders else 0.0
    break_even = fixed / margin if margin > 0 else None
    paid = float(result["paid_new"])
    return Outcome(
        orders=orders,
        new_customers=float(result["new_customers"]),
        net_revenue=revenue,
        cost_of_goods=float(result["cogs"]),
        ad_spend=float(result["ads"]),
        staffing=float(result["staffing"]),
        other_expenses=float(result["other"]),
        profit=float(result["profit"]),
        cost_per_paid_customer=float(result["ads"]) / paid if paid >= 1 else None,
        break_even_orders=break_even,
        break_even_revenue=break_even * revenue / orders if break_even is not None else None,
    )


def _year_by_year(db: Session, org_id: int, end: Period) -> float | None:
    """How unevenly quarters grew on the same quarter a year before."""
    quarters = []
    for i in range(8):
        last = end.end - timedelta(days=91 * i)
        first = last - timedelta(days=90)
        if first < end.start:
            return None
        quarters.append(metrics.total(metrics.ledger(db, org_id, Period(start=first, end=last))))
    if any(q.orders == 0 for q in quarters):
        return None
    growth = [quarters[i].orders / quarters[i + 4].orders for i in range(4)]
    return float(np.std(growth, ddof=1) / np.mean(growth))


def _quarterly(db: Session, org_id: int, history: Period) -> tuple[float | None, float | None]:
    """How much repeat buying and the cost of goods varied over the last four quarters."""
    kept, costs = [], []
    for i in range(4):
        last = history.end - timedelta(days=91 * i)
        if last - timedelta(days=180) < history.start:
            return None, None
        before, again = metrics._retention(db, org_id, last)
        totals = metrics.total(
            metrics.ledger(db, org_id, Period(start=last - timedelta(days=90), end=last))
        )
        if not before or not again or not totals.gross_sales:
            return None, None
        kept.append(again / before)
        costs.append(totals.cogs / totals.gross_sales)
    return (
        float(np.std(kept, ddof=1) / np.mean(kept)),
        float(np.std(costs, ddof=1) / np.mean(costs)),
    )


def simulate(db: Session, org_id: int, scenario: ScenarioIn) -> SimulationOut:
    b = base(db, org_id)
    history = metrics.history(db, org_id)
    unchanged = ScenarioIn(price_response=scenario.price_response, ad_response=scenario.ad_response)
    central = {
        "price_response": scenario.price_response,
        "ad_response": scenario.ad_response,
    }
    before, after = project(b, unchanged, **central), project(b, scenario, **central)

    demand_spread = _year_by_year(db, org_id, history)
    repeat_spread, cost_spread = _quarterly(db, org_id, history)
    spreads = {
        "demand": (demand_spread, 0.15),
        "repeat": (repeat_spread, 0.1),
        "goods_cost": (cost_spread, 0.05),
    }
    rng = np.random.default_rng(11)
    drawn: dict[str, Number] = {
        name: np.maximum(rng.normal(1, fallback if spread is None else spread, DRAWS), 0.05)
        for name, (spread, fallback) in spreads.items()
    }
    price_range = (scenario.price_response - 0.8, min(scenario.price_response + 0.8, 0.0))
    ad_range = (max(scenario.ad_response - 0.3, 0.0), min(scenario.ad_response + 0.3, 1.0))
    drawn["price_response"] = rng.triangular(
        price_range[0], scenario.price_response, max(price_range[1], price_range[0] + 1e-6), DRAWS
    )
    drawn["ad_response"] = rng.triangular(ad_range[0], scenario.ad_response, ad_range[1], DRAWS)
    # The same draws for both, so luck does not decide which one looks better.
    simulated, simulated_before = project(b, scenario, **drawn), project(b, unchanged, **drawn)
    profit = np.broadcast_to(np.asarray(simulated["profit"], dtype=float), (DRAWS,))
    counts, edges = np.histogram(profit, bins=24)

    def ranged(name: str) -> UncertainRange:
        low, middle, high = np.quantile(simulated[name], [0.05, 0.5, 0.95])
        return UncertainRange(low=float(low), middle=float(middle), high=float(high))

    added = sum(max(float(after[k]) - float(before[k]), 0.0) for k in ("ads", "staffing")) + max(
        b.fixed * scenario.operating_expenses, 0.0
    )
    gain = float(after["profit"]) - float(before["profit"])

    sensitivity = []
    for key, label in LEVERS.items():
        lower, upper = (
            float(
                project(
                    b,
                    scenario.model_copy(
                        update={key: (1 + getattr(scenario, key)) * (1 + step) - 1}
                    ),
                    **central,
                )["profit"]
            )
            - float(after["profit"])
            for step in (-STEP, STEP)
        )
        sensitivity.append(Sensitivity(key=key, label=label, decrease=lower, increase=upper))
    sensitivity.sort(key=lambda s: -max(abs(s.decrease), abs(s.increase)))

    def measured(name: str, how: str) -> dict[str, str]:
        spread, fallback = spreads[name]
        known = spread is not None
        size = fallback if spread is None else spread
        return {
            "distribution": f"Normal, average 100%, spread {size:.1%}",
            "origin": "measured" if known else "assumed",
            "reason": how if known else "Too little history to measure it, so a typical value.",
        }

    return SimulationOut(
        history=b.period,
        recorded=_outcome(before),
        scenario=_outcome(after),
        added_spending=added,
        added_profit=gain,
        return_on_added=gain / added if added >= 1 else None,
        draws=DRAWS,
        revenue_range=ranged("revenue"),
        profit_range=ranged("profit"),
        chance_of_loss=float(np.mean(profit < 0)),
        chance_of_gain=float(np.mean(profit > simulated_before["profit"]))
        if after["profit"] != before["profit"]
        else None,
        histogram=[
            HistogramBin(start=float(a), end=float(z), share=float(c) / DRAWS)
            for a, z, c in zip(edges, edges[1:], counts, strict=False)
        ],
        sensitivity=sensitivity,
        assumptions=[
            Assumption(
                label="Response to price",
                value=f"A 1% price rise changes orders by {scenario.price_response:g}%".replace(
                    "-", "−"
                ),
                distribution=f"Triangular, {price_range[0]:.1f} to {price_range[1]:.1f}".replace(
                    "-", "−"
                ),
                origin="assumed",
                reason="Product prices never changed in the records, so it cannot be measured.",
            ),
            Assumption(
                label="Response to ad budget",
                value=f"A 1% larger budget brings {scenario.ad_response:g}% more ad customers",
                distribution=f"Triangular, {ad_range[0]:.1f} to {ad_range[1]:.1f}",
                origin="assumed",
                reason="Marketing Intelligence shows the measured pattern, which is too wide to "
                "rely on alone.",
            ),
            Assumption(
                label="Overall demand",
                value="Same as the recorded year",
                **measured("demand", "How unevenly quarters grew on the year before."),
            ),
            Assumption(
                label="Repeat buying",
                value="Same as the recorded year",
                **measured("repeat", "How much 90-day retention moved between quarters."),
            ),
            Assumption(
                label="Cost of goods",
                value="Same cost per order as the recorded year",
                **measured("goods_cost", "How much its share of sales moved between quarters."),
            ),
        ],
        limitations=[
            "A scenario is a calculation from assumptions, not a forecast. It repeats the recorded "
            "year with your changes and adds no growth or season of its own.",
            "Each uncertain input is drawn on its own and holds for the whole year. In reality "
            "they move together.",
            "Shipping and payment fees follow revenue. Staffing stays as set, even if orders "
            "double.",
        ],
    )
