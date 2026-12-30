"""Business metrics. All money figures derive from one daily ledger query, so the KPI tiles,
the charts and the forecast can never disagree with each other."""

from calendar import monthrange
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.engine import RowMapping
from sqlalchemy.orm import Session

from app.schemas import (
    BreakdownOut,
    CategoryRow,
    ChannelRow,
    Comparison,
    Figure,
    Metric,
    Period,
    SeriesOut,
    SeriesPoint,
    SummaryOut,
)

RETENTION_WINDOW = 90
LTV_WINDOW = 365
MIN_LTV_COHORT = 30


class NoBusinessData(Exception):
    """The organization has no orders yet."""


class EmptyRange(Exception):
    """The requested dates hold no data."""


# Cancelled orders never count. Refunds are booked on the order date. A month's operating
# expenses are spread evenly over its days, so any date range gets its fair share.
_LEDGER = text("""
with kept as (
    select id, order_date, subtotal, discount, refund_amount from orders
    where org_id = :org and status <> 'cancelled' and order_date between :start and :end
), sales as (
    select order_date as day, count(*) as orders, sum(subtotal) as gross_sales,
           sum(discount) as discounts, sum(refund_amount) as refunds
    from kept group by 1
), costs as (
    select k.order_date as day, sum(i.quantity * i.unit_cost) as cogs
    from order_items i join kept k on k.id = i.order_id where i.org_id = :org group by 1
), ads as (
    select spend_date as day, sum(amount) as ad_spend from ad_spend
    where org_id = :org and spend_date between :start and :end group by 1
), visits as (
    select visit_date as day, sum(sessions) as sessions from daily_traffic
    where org_id = :org and visit_date between :start and :end group by 1
), opex as (
    select month, sum(amount) / extract(day from month + interval '1 month - 1 day') as per_day
    from operating_expenses where org_id = :org group by month
)
select d::date as day,
       coalesce(orders, 0)::int as orders, coalesce(sessions, 0)::int as sessions,
       coalesce(gross_sales, 0)::float8 as gross_sales, coalesce(discounts, 0)::float8 as discounts,
       coalesce(refunds, 0)::float8 as refunds, coalesce(cogs, 0)::float8 as cogs,
       coalesce(ad_spend, 0)::float8 as ad_spend, coalesce(per_day, 0)::float8 as opex
from generate_series(cast(:start as date), cast(:end as date), interval '1 day') d
left join sales on sales.day = d::date
left join costs on costs.day = d::date
left join ads on ads.day = d::date
left join visits on visits.day = d::date
left join opex on opex.month = date_trunc('month', d)::date
order by 1
""")


@dataclass(frozen=True)
class Totals:
    orders: int
    sessions: int
    gross_sales: float
    discounts: float
    refunds: float
    cogs: float
    ad_spend: float
    opex: float

    @property
    def net_revenue(self) -> float:
        return self.gross_sales - self.discounts - self.refunds

    @property
    def gross_profit(self) -> float:
        return self.net_revenue - self.cogs

    @property
    def operating_profit(self) -> float:
        return self.gross_profit - self.ad_spend - self.opex


def ledger(db: Session, org_id: int, period: Period) -> Sequence[RowMapping]:
    params = {"org": org_id, "start": period.start, "end": period.end}
    return db.execute(_LEDGER, params).mappings().all()


def total(rows: Sequence[RowMapping]) -> Totals:
    return Totals(**{f: sum(row[f] for row in rows) for f in Totals.__dataclass_fields__})


def history(db: Session, org_id: int) -> Period:
    """The span the organization has orders for. "Today" for every metric is its last day."""
    query = text("select min(order_date), max(order_date) from orders where org_id = :org")
    first, last = db.execute(query, {"org": org_id}).one()
    if first is None:
        raise NoBusinessData
    return Period(start=first, end=last)


def resolve_period(available: Period, start: date | None, end: date | None) -> Period:
    """Clamp a requested range to the data. Defaults to the last 90 days."""
    last = min(end or available.end, available.end)
    first = max(start or last - timedelta(days=89), available.start)
    if first > last:
        raise EmptyRange(
            f"No data in that range. History runs {available.start} to {available.end}."
        )
    return Period(start=first, end=last)


def comparison_period(period: Period, available: Period, mode: Comparison) -> Period | None:
    length = (period.end - period.start).days + 1
    shift = timedelta(days=365 if mode == "year" else length)
    # Ranges longer than a year would overlap themselves when shifted by one year.
    if mode == "year" and length > 366:
        return None
    shifted = Period(start=period.start - shift, end=period.end - shift)
    return shifted if shifted.start >= available.start else None


def _acquired(db: Session, org_id: int, period: Period) -> int:
    query = text(
        "select count(*) from customers where org_id = :org and acquired_on between :start and :end"
    )
    count = db.scalar(query, {"org": org_id, "start": period.start, "end": period.end})
    return int(count or 0)


def _retention(db: Session, org_id: int, end: date) -> tuple[int, int]:
    """(customers active in the earlier 90 days, how many of them bought again in the last 90)"""
    query = text("""
        with recent as (
            select customer_id, bool_or(order_date <= :split) as before,
                   bool_or(order_date > :split) as after
            from orders where org_id = :org and status <> 'cancelled'
              and order_date > :begin and order_date <= :end
            group by customer_id
        )
        select count(*) filter (where before), count(*) filter (where before and after) from recent
    """)
    window = timedelta(days=RETENTION_WINDOW)
    row = db.execute(
        query, {"org": org_id, "begin": end - 2 * window, "split": end - window, "end": end}
    ).one()
    return int(row[0]), int(row[1])


def _lifetime_value(db: Session, org_id: int, cohort: Period) -> tuple[int, float]:
    """(cohort size, gross profit the cohort produced in each customer's first 365 days)"""
    query = text("""
        with cohort as (
            select id, acquired_on from customers
            where org_id = :org and acquired_on between :start and :end
        ), cost as (
            select o.id, sum(i.quantity * i.unit_cost) as cogs
            from orders o join order_items i on i.order_id = o.id and i.org_id = o.org_id
            where o.org_id = :org group by o.id
        )
        select (select count(*) from cohort),
               coalesce(sum(o.subtotal - o.discount - o.refund_amount - cost.cogs), 0)::float8
        from cohort c
        join orders o on o.org_id = :org and o.customer_id = c.id and o.status <> 'cancelled'
             and o.order_date between c.acquired_on and c.acquired_on + 364
        join cost on cost.id = o.id
    """)
    row = db.execute(query, {"org": org_id, "start": cohort.start, "end": cohort.end}).one()
    return int(row[0]), float(row[1])


def _money(label: str, value: float) -> Figure:
    return Figure(label=label, value=round(value, 2), unit="currency")


def _count(label: str, value: float) -> Figure:
    return Figure(label=label, value=value, unit="number")


def _metrics_for(db: Session, org_id: int, period: Period, available: Period) -> list[Metric]:
    t = total(ledger(db, org_id, period))
    new_customers = _acquired(db, org_id, period)

    revenue = Metric(
        key="net_revenue",
        label="Net revenue",
        unit="currency",
        value=t.net_revenue,
        change_kind="relative",
        higher_is_better=True,
        formula="Gross sales − discounts − refunds",
        inputs=[
            _money("Gross sales", t.gross_sales),
            _money("Discounts", t.discounts),
            _money("Refunds", t.refunds),
        ],
        sources=["orders"],
        notes=["Cancelled orders are excluded.", "A refund counts on the date of its order."],
    )
    profit = Metric(
        key="operating_profit",
        label="Operating profit",
        unit="currency",
        value=t.operating_profit,
        change_kind="absolute",
        higher_is_better=True,
        formula="Net revenue − cost of goods − ad spend − operating expenses",
        inputs=[
            _money("Net revenue", t.net_revenue),
            _money("Cost of goods", t.cogs),
            _money("Ad spend", t.ad_spend),
            _money("Operating expenses", t.opex),
        ],
        sources=["orders", "order_items", "ad_spend", "operating_expenses"],
        notes=[
            "Monthly expenses are spread evenly across the days of their month.",
            "Refunded goods still count as a cost, because returns are not assumed resaleable.",
        ],
    )
    cac = Metric(
        key="cac",
        label="Acquisition cost",
        unit="currency",
        value=t.ad_spend / new_customers if new_customers else None,
        unavailable_reason=None if new_customers else "No new customers in this period.",
        change_kind="relative",
        higher_is_better=False,
        formula="Ad spend ÷ new customers",
        inputs=[_money("Ad spend", t.ad_spend), _count("New customers", new_customers)],
        sources=["ad_spend", "customers"],
        notes=[
            "Blended: customers who arrived without an ad are in the denominator, so the cost "
            "of an ad-driven customer is higher.",
        ],
    )

    cohort_end = period.end - timedelta(days=LTV_WINDOW - 1)
    cohort_start = max(available.start, cohort_end - timedelta(days=LTV_WINDOW - 1))
    size, cohort_profit = 0, 0.0
    if cohort_end >= cohort_start:
        cohort = Period(start=cohort_start, end=cohort_end)
        size, cohort_profit = _lifetime_value(db, org_id, cohort)
    ltv = Metric(
        key="ltv",
        label="1-year customer value",
        unit="currency",
        value=cohort_profit / size if size >= MIN_LTV_COHORT else None,
        unavailable_reason=None
        if size >= MIN_LTV_COHORT
        else "Needs customers with a full year of history before the period ends.",
        change_kind="relative",
        higher_is_better=True,
        formula="Gross profit from a cohort's first 365 days ÷ customers in the cohort",
        inputs=[_money("Cohort gross profit", cohort_profit), _count("Cohort customers", size)],
        sources=["customers", "orders", "order_items"],
        notes=[
            f"Cohort: customers acquired {cohort_start} to {cohort_end}."
            if size
            else "No cohort has completed its first year at this date.",
            "Observed, not projected. Value after the first year is left out.",
        ],
    )

    conversion = Metric(
        key="conversion_rate",
        label="Conversion rate",
        unit="percent",
        value=t.orders / t.sessions if t.sessions else None,
        unavailable_reason=None if t.sessions else "No sessions recorded in this period.",
        change_kind="points",
        higher_is_better=True,
        formula="Orders ÷ sessions",
        inputs=[_count("Orders", t.orders), _count("Sessions", t.sessions)],
        sources=["orders", "daily_traffic"],
        notes=["Cancelled orders are excluded."],
    )

    enough_history = period.end - timedelta(days=2 * RETENTION_WINDOW - 1) >= available.start
    before, again = _retention(db, org_id, period.end) if enough_history else (0, 0)
    split = period.end - timedelta(days=RETENTION_WINDOW)
    retention = Metric(
        key="retention_rate",
        label="90-day retention",
        unit="percent",
        value=again / before if before else None,
        unavailable_reason=None if before else "Needs 180 days of history before the period ends.",
        change_kind="points",
        higher_is_better=True,
        formula="Customers who bought in both 90-day windows ÷ customers in the earlier window",
        inputs=[
            _count("Customers in the earlier window", before),
            _count("Of those, bought again", again),
        ],
        sources=["orders"],
        notes=[
            f"The later window is the 90 days after {split}.",
            "Measured at the end of the period, whatever its length.",
        ],
    )
    return [revenue, profit, cac, ltv, conversion, retention]


def summary(
    db: Session, org_id: int, start: date | None, end: date | None, mode: Comparison
) -> SummaryOut:
    available = history(db, org_id)
    period = resolve_period(available, start, end)
    compared = comparison_period(period, available, mode)
    metrics = _metrics_for(db, org_id, period, available)
    if compared:
        earlier = _metrics_for(db, org_id, compared, available)
        for metric, old in zip(metrics, earlier, strict=True):
            metric.comparison_value = old.value
            if metric.value is None or old.value is None:
                continue
            if metric.change_kind != "relative":
                metric.change = metric.value - old.value
            elif old.value:
                metric.change = metric.value / old.value - 1
    return SummaryOut(period=period, comparison_period=compared, history=available, metrics=metrics)


def series(db: Session, org_id: int, start: date | None, end: date | None) -> SeriesOut:
    period = resolve_period(history(db, org_id), start, end)
    rows = ledger(db, org_id, period)
    interval: Literal["day", "week", "month"] = (
        "day" if len(rows) <= 31 else "week" if len(rows) <= 184 else "month"
    )

    def bucket(day: date) -> Any:
        if interval == "month":
            return day.replace(day=1)
        # Weeks count back from the period's end so the latest point is always a full week.
        return day if interval == "day" else -((period.end - day).days // 7)

    groups: dict[Any, list[RowMapping]] = {}
    for row in rows:
        groups.setdefault(bucket(row["day"]), []).append(row)

    points = []
    for group in groups.values():
        first, last, t = group[0]["day"], group[-1]["day"], total(group)
        full = {"day": 1, "week": 7, "month": monthrange(first.year, first.month)[1]}[interval]
        points.append(
            SeriesPoint(
                start=first,
                end=last,
                days=len(group),
                partial=len(group) < full,
                net_revenue=round(t.net_revenue, 2),
                gross_profit=round(t.gross_profit, 2),
                ad_spend=round(t.ad_spend, 2),
                operating_expenses=round(t.opex, 2),
                operating_profit=round(t.operating_profit, 2),
                orders=t.orders,
                sessions=t.sessions,
            )
        )
    return SeriesOut(period=period, interval=interval, points=points)


def channels(db: Session, org_id: int, period: Period) -> list[ChannelRow]:
    query = text("""
        with sales as (
            select channel, count(*) as orders,
                   sum(subtotal - discount - refund_amount) as revenue
            from orders where org_id = :org and status <> 'cancelled'
              and order_date between :start and :end group by 1
        ), costs as (
            select o.channel, sum(i.quantity * i.unit_cost) as cogs
            from orders o join order_items i on i.order_id = o.id and i.org_id = o.org_id
            where o.org_id = :org and o.status <> 'cancelled'
              and o.order_date between :start and :end group by 1
        ), ads as (
            select c.channel, sum(s.amount) as spend
            from ad_spend s join campaigns c on c.id = s.campaign_id and c.org_id = s.org_id
            where s.org_id = :org and s.spend_date between :start and :end group by 1
        ), visits as (
            select channel, sum(sessions) as sessions from daily_traffic
            where org_id = :org and visit_date between :start and :end group by 1
        )
        select channel, coalesce(orders, 0)::int as orders, coalesce(sessions, 0)::int as sessions,
               coalesce(revenue, 0)::float8 as revenue, coalesce(cogs, 0)::float8 as cogs,
               coalesce(spend, 0)::float8 as spend
        from visits full join sales using (channel) full join costs using (channel)
             full join ads using (channel)
        order by revenue desc
    """)
    rows = db.execute(query, {"org": org_id, "start": period.start, "end": period.end}).mappings()
    return [
        ChannelRow(
            channel=r["channel"],
            orders=r["orders"],
            sessions=r["sessions"],
            conversion_rate=r["orders"] / r["sessions"] if r["sessions"] else None,
            net_revenue=round(r["revenue"], 2),
            gross_profit=round(r["revenue"] - r["cogs"], 2),
            ad_spend=round(r["spend"], 2),
            contribution=round(r["revenue"] - r["cogs"] - r["spend"], 2),
            roas=r["revenue"] / r["spend"] if r["spend"] else None,
        )
        for r in rows
    ]


def category_revenue(db: Session, org_id: int, period: Period) -> dict[str, float]:
    """Net revenue by category. Order-level discounts and refunds are shared across the lines
    in proportion to their price, so the categories add up to net revenue."""
    query = text("""
        select p.category,
               sum(i.quantity * i.unit_price
                   * (o.subtotal - o.discount - o.refund_amount) / nullif(o.subtotal, 0))::float8
        from orders o
        join order_items i on i.order_id = o.id and i.org_id = o.org_id
        join products p on p.id = i.product_id and p.org_id = i.org_id
        where o.org_id = :org and o.status <> 'cancelled' and o.order_date between :start and :end
        group by 1 order by 2 desc
    """)
    rows = db.execute(query, {"org": org_id, "start": period.start, "end": period.end})
    return {category: float(revenue or 0) for category, revenue in rows}


def breakdown(
    db: Session, org_id: int, start: date | None, end: date | None, mode: Comparison
) -> BreakdownOut:
    available = history(db, org_id)
    period = resolve_period(available, start, end)
    compared = comparison_period(period, available, mode)
    now = category_revenue(db, org_id, period)
    before = category_revenue(db, org_id, compared) if compared else {}
    return BreakdownOut(
        period=period,
        comparison_period=compared,
        channels=channels(db, org_id, period),
        categories=[
            CategoryRow(
                category=c,
                net_revenue=round(now.get(c, 0), 2),
                comparison_revenue=round(before.get(c, 0), 2) if compared else None,
                change=now.get(c, 0) / before[c] - 1 if before.get(c) else None,
            )
            # Categories that sold only in the comparison period still show, as a fall to zero.
            for c in [*now, *(c for c in before if c not in now)]
        ],
    )
