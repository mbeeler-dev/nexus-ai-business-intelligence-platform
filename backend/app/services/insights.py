"""Alerts found by fixed rules over stored data. No language model is involved."""

from datetime import date, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas import Figure, Insight, InsightsOut, Period
from app.services import metrics

WINDOW = 90
_ORDER = {"critical": 0, "warning": 1, "positive": 2}


def _usd(value: float) -> str:
    return f"${value:,.0f}"


def insights(db: Session, org_id: int, end: date | None) -> InsightsOut:
    available = metrics.history(db, org_id)
    period = metrics.resolve_period(available, None, end)
    params = {"org": org_id, "start": period.start, "end": period.end}
    last_year = metrics.comparison_period(period, available, "year")
    found: list[Insight] = []

    for row in metrics.channels(db, org_id, period):
        if row.ad_spend > 0 and row.contribution < 0:
            found.append(
                Insight(
                    id=f"channel-loss-{row.channel}",
                    severity="critical",
                    title=f"{row.channel} costs more than it earns",
                    detail=f"It spent {_usd(row.ad_spend)} to produce {_usd(row.gross_profit)} of "
                    f"gross profit, a loss of {_usd(-row.contribution)} before overheads.",
                    evidence=[
                        Figure(label="Ad spend", value=row.ad_spend, unit="currency"),
                        Figure(label="Gross profit", value=row.gross_profit, unit="currency"),
                        Figure(label="Revenue per ad dollar", value=row.roas or 0, unit="ratio"),
                    ],
                    rule="Ad spend is higher than gross profit from the channel's orders.",
                )
            )

    if last_year:
        now = metrics.category_revenue(db, org_id, period)
        before = metrics.category_revenue(db, org_id, last_year)
        for category, old in before.items():
            change = now.get(category, 0) / old - 1 if old else 0
            if abs(change) < 0.25 or old < 0.02 * sum(before.values()):
                continue
            falling = change < 0
            found.append(
                Insight(
                    id=f"category-{category}",
                    severity="warning" if falling else "positive",
                    title=f"{category} revenue is {'down' if falling else 'up'} {abs(change):.0%} "
                    "on last year",
                    detail=f"{_usd(now.get(category, 0))} against {_usd(old)} in the same "
                    f"{WINDOW} days a year earlier.",
                    evidence=[
                        Figure(label="This year", value=now.get(category, 0), unit="currency"),
                        Figure(label="Last year", value=old, unit="currency"),
                    ],
                    rule="Category revenue moved 25% or more against the same days last year.",
                )
            )

    refunds = text("""
        with lines as (
            select p.name, o.status = 'refunded' as refunded
            from orders o join order_items i on i.order_id = o.id and i.org_id = o.org_id
            join products p on p.id = i.product_id and p.org_id = i.org_id
            where o.org_id = :org and o.status <> 'cancelled'
              and o.order_date between :start and :end
        )
        select name, count(*) as sold, avg(refunded::int)::float8 as rate,
               (select avg(refunded::int)::float8 from lines) as average
        from lines group by name
        having count(*) >= 30 and avg(refunded::int) > 3 * (select avg(refunded::int) from lines)
        order by rate desc
    """)
    for r in db.execute(refunds, params).mappings():
        found.append(
            Insight(
                id=f"refunds-{r['name']}",
                severity="critical",
                title=f"{r['name']} is refunded {r['rate'] / r['average']:.0f}× more than average",
                detail=f"{r['rate']:.0%} of the {r['sold']} order lines with this product were on "
                f"refunded orders. The average is {r['average']:.1%}.",
                evidence=[
                    Figure(label="Order lines", value=r["sold"], unit="number"),
                    Figure(label="Refunded", value=r["rate"], unit="percent"),
                    Figure(label="Average refunded", value=r["average"], unit="percent"),
                ],
                rule="Refund rate over 3× the average, on at least 30 order lines.",
            )
        )

    if last_year:
        delivery = text("""
            select avg(delivery_days)::float8 from orders
            where org_id = :org and order_date between :start and :end
        """)
        now_days = db.scalar(delivery, params)
        old_days = db.scalar(
            delivery, {"org": org_id, "start": last_year.start, "end": last_year.end}
        )
        if now_days and old_days and now_days > 1.25 * old_days:
            found.append(
                Insight(
                    id="delivery-slower",
                    severity="critical",
                    title=f"Delivery now takes {now_days:.1f} days, up from {old_days:.1f}",
                    detail="Average time from order to delivery, against the same days last year.",
                    evidence=[
                        Figure(label="This year", value=now_days, unit="days"),
                        Figure(label="Last year", value=old_days, unit="days"),
                    ],
                    rule="Average delivery time rose by more than 25% on last year.",
                )
            )

    # Stock is a snapshot, so it only means something when looking at the present.
    if period.end == available.end:
        stock = text("""
            select p.name, s.on_hand, s.lead_time_days, sum(i.quantity) / 60.0 as per_day
            from inventory s
            join products p on p.id = s.product_id and p.org_id = s.org_id
            join order_items i on i.product_id = p.id and i.org_id = p.org_id
            join orders o on o.id = i.order_id and o.org_id = i.org_id
            where s.org_id = :org and o.status <> 'cancelled'
              and o.order_date > :since and o.order_date <= :end
            group by p.name, s.on_hand, s.lead_time_days
            having s.on_hand < s.lead_time_days * sum(i.quantity) / 60.0
            order by s.on_hand / (sum(i.quantity) / 60.0)
        """)
        low = list(
            db.execute(
                stock, {"org": org_id, "since": period.end - timedelta(days=60), "end": period.end}
            ).mappings()
        )
        if low:
            names = ", ".join(r["name"] for r in low[:3])
            found.append(
                Insight(
                    id="stock-cover",
                    severity="warning",
                    title=f"{len(low)} products will sell out before a reorder can arrive"
                    if len(low) > 1
                    else f"{low[0]['name']} will sell out before a reorder can arrive",
                    detail=f"Shortest cover first: {names}.",
                    evidence=[
                        Figure(
                            label=f"{r['name']}: days of stock left",
                            value=round(float(r["on_hand"] / r["per_day"]), 1),
                            unit="days",
                        )
                        for r in low[:6]
                    ],
                    rule="Stock on hand ÷ average daily sales (last 60 days) is under the "
                    "supplier lead time.",
                )
            )

    found.sort(key=lambda i: _ORDER[i.severity])
    return InsightsOut(period=Period(start=period.start, end=period.end), insights=found)
