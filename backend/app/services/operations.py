"""Sales pipeline, customer signals, overheads and data checks, computed from stored records."""

from calendar import monthrange
from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas import Period, StatementLine, StatementOut
from app.services import metrics

Rows = list[dict[str, Any]]


def _rows(db: Session, sql: str, org_id: int, period: Period) -> Rows:
    params = {"org": org_id, "start": period.start, "end": period.end}
    return [dict(row) for row in db.execute(text(sql), params).mappings()]


def pipeline(db: Session, org_id: int, period: Period) -> tuple[dict[str, Any], Rows]:
    """Open wholesale leads now, and how leads that closed in the period turned out."""
    [totals] = _rows(
        db,
        """
        select count(*) filter (where created_on <= :end
                 and (closed_on is null or closed_on > :end)) as open_leads,
               coalesce(sum(estimated_value) filter (where created_on <= :end
                 and (closed_on is null or closed_on > :end)), 0)::float8 as open_value,
               count(*) filter (where status = 'won' and closed_on between :start and :end) as won,
               count(*) filter (where status = 'lost' and closed_on between :start and :end) as lost
        from leads where org_id = :org
        """,
        org_id,
        period,
    )
    closed = totals["won"] + totals["lost"]
    totals["win_rate"] = totals["won"] / closed if closed else None
    sources = _rows(
        db,
        """
        select source as lead_source, count(*) as closed,
               avg((status = 'won')::int)::float8 as win_rate
        from leads where org_id = :org and closed_on between :start and :end
        group by source order by win_rate desc, source
        """,
        org_id,
        period,
    )
    return totals, sources


def customer_signals(db: Session, org_id: int, period: Period) -> tuple[Rows, Rows]:
    """Support tickets by topic, and the products with the lowest ratings."""
    tickets = _rows(
        db,
        """
        select topic, count(*) as tickets,
               count(*)::float8 / sum(count(*)) over () as share,
               avg(resolution_hours)::float8 as average_hours
        from support_tickets where org_id = :org and opened_on between :start and :end
        group by topic order by tickets desc, topic
        """,
        org_id,
        period,
    )
    ratings = _rows(
        db,
        """
        select p.name as product, count(*) as reviews, avg(r.rating)::float8 as rating
        from product_reviews r join products p on p.org_id = r.org_id and p.id = r.product_id
        where r.org_id = :org and r.reviewed_on between :start and :end
        group by p.name having count(*) >= 5 order by rating, p.name limit 3
        """,
        org_id,
        period,
    )
    return tickets, ratings


def expenses(db: Session, org_id: int, period: Period) -> Rows:
    """Overheads by category for the calendar months that fall entirely inside the period."""
    return _rows(
        db,
        """
        select category, sum(amount)::float8 as amount, count(*) as months
        from operating_expenses
        where org_id = :org and month >= :start
          and month + interval '1 month - 1 day' <= :end
        group by category order by amount desc
        """,
        org_id,
        period,
    )


def data_checks(db: Session, org_id: int) -> Rows:
    """Problems that would make other figures wrong. Each check counts the affected records."""
    span = metrics.history(db, org_id)
    return _rows(
        db,
        """
        select 'Days without any order' as name,
               (select count(*) from generate_series(cast(:start as date), :end, interval '1 day') d
                where not exists (select 1 from orders where org_id = :org and order_date = d::date)
               ) as affected
        union all
        select 'Orders without any order lines', count(*) from orders o
        where o.org_id = :org and not exists
              (select 1 from order_items i where i.org_id = o.org_id and i.order_id = o.id)
        union all
        select 'Order lines sold below cost', count(*) from order_items
        where org_id = :org and unit_price < unit_cost
        union all
        select 'Reviews dated after the last order', count(*) from product_reviews
        where org_id = :org and reviewed_on > :end
        """,
        org_id,
        span,
    )


def statement(db: Session, org_id: int, months: int = 12) -> StatementOut:
    """Profit and loss for the latest months, from the same ledger as every other figure."""
    span = metrics.history(db, org_id)
    first = span.end.year * 12 + span.end.month - months
    start = max(span.start, date(first // 12, first % 12 + 1, 1))
    by_month: dict[date, list[Any]] = {}
    for row in metrics.ledger(db, org_id, Period(start=start, end=span.end)):
        by_month.setdefault(row["day"].replace(day=1), []).append(row)
    totals = [metrics.total(rows) for rows in by_month.values()]
    # A month cut short by the end of the history gets the same share of its expenses.
    share = {m: len(rows) / monthrange(m.year, m.month)[1] for m, rows in by_month.items()}
    booked: dict[str, dict[date, float]] = {}
    for row in db.execute(
        text("""
        select category, month, amount::float8 as amount from operating_expenses
        where org_id = :org and month between :start and :end order by category, month
        """),
        {"org": org_id, "start": min(by_month), "end": span.end},
    ).mappings():
        booked.setdefault(row["category"], {})[row["month"]] = row["amount"]

    def line(label: str, values: list[float | None], kind: Any = "amount") -> StatementLine:
        return StatementLine(label=label, kind=kind, values=values)

    def of_revenue(amounts: list[float]) -> list[float | None]:
        return [
            a / t.net_revenue if t.net_revenue > 0 else None
            for a, t in zip(amounts, totals, strict=True)
        ]

    return StatementOut(
        months=list(by_month),
        lines=[
            line("Gross sales", [t.gross_sales for t in totals]),
            line("Discounts", [-t.discounts for t in totals]),
            line("Refunds", [-t.refunds for t in totals]),
            line("Net revenue", [t.net_revenue for t in totals], "total"),
            line("Cost of goods", [-t.cogs for t in totals]),
            line("Gross profit", [t.gross_profit for t in totals], "total"),
            line("Gross margin", of_revenue([t.gross_profit for t in totals]), "share"),
            line("Ad spend", [-t.ad_spend for t in totals]),
            *(
                line(name, [-amounts.get(m, 0.0) * share[m] for m in by_month])
                for name, amounts in booked.items()
            ),
            line("Operating profit", [t.operating_profit for t in totals], "total"),
            line("Operating margin", of_revenue([t.operating_profit for t in totals]), "share"),
        ],
    )
