"""What a workflow can read: this company's own records, and connected services."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db import org_session
from app.integrations import service
from app.integrations.connectors import CONNECTORS
from app.models import Customer, Lead, Role
from app.schemas import Driver, Period
from app.security import roles_up_to
from app.services import anomalies, marketing, metrics, operations, predictions

Rows = list[dict[str, Any]]


@dataclass(frozen=True)
class Ask:
    org_id: int
    # Whose rights the run has.
    role: str
    days: int
    limit: int
    # What started the run, such as the leads of one import.
    input: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Source:
    title: str
    description: str
    # Field name to "text" or "number". Empty when only the service knows its columns.
    fields: dict[str, str]
    load: Callable[[Ask], Rows]
    provider: str | None = None


def _why(drivers: list[Driver]) -> str:
    return "; ".join(f"{d.label}: {d.value}" for d in drivers)


def _contacts_allowed(ask: Ask) -> bool:
    """Email addresses are for people who work with them, not for viewers."""
    return Role.ANALYST in roles_up_to(ask.role)


def _leads(db: Session, ask: Ask) -> Rows:
    scored = predictions.lead_scores(db, ask.org_id).rows
    if (only := ask.input.get("lead_ids")) is not None:
        scored = [s for s in scored if s.lead_id in only]
    scored = scored[: ask.limit]
    ids = [s.lead_id for s in scored]
    emails = dict(
        db.execute(
            select(Lead.id, Lead.contact_email).where(Lead.org_id == ask.org_id, Lead.id.in_(ids))
        ).all()
    )
    return [
        {
            "company": s.company,
            **({"email": emails[s.lead_id]} if _contacts_allowed(ask) else {}),
            "industry": s.industry,
            "lead_source": s.source,
            "value": s.value,
            "win_chance": round(s.probability, 4),
            "expected_value": round(s.expected_value, 2),
            "reasons": _why(s.drivers),
        }
        for s in scored
    ]


def _churn(db: Session, ask: Ask) -> Rows:
    at_risk = predictions.churn(db, ask.org_id, limit=ask.limit).rows
    ids = [r.customer_id for r in at_risk]
    emails = dict(
        db.execute(
            select(Customer.id, Customer.email).where(
                Customer.org_id == ask.org_id, Customer.id.in_(ids)
            )
        ).all()
    )
    return [
        {
            "customer": r.name,
            **({"email": emails[r.customer_id]} if _contacts_allowed(ask) else {}),
            "orders": r.orders,
            "spend": round(r.spend, 2),
            "loss_chance": round(r.probability, 4),
            "spend_at_risk": round(r.spend_at_risk, 2),
            "reasons": _why(r.drivers),
        }
        for r in at_risk
    ]


def _start(db: Session, ask: Ask) -> tuple[Any, Any]:
    end = metrics.history(db, ask.org_id).end
    return end - timedelta(days=ask.days - 1), end


def _metrics(db: Session, ask: Ask) -> Rows:
    result = metrics.summary(db, ask.org_id, *_start(db, ask), "previous")
    return [
        {
            "metric": m.label,
            "value": m.value,
            "before": m.comparison_value,
            # A share. Left out where the figure only moves in dollars.
            "change": None if m.change_kind == "absolute" else m.change,
            "better": m.change is not None and m.change != 0
            and (m.change > 0) == m.higher_is_better,
        }
        for m in result.metrics
        if m.value is not None
    ]  # fmt: skip


def _channels(db: Session, ask: Ask) -> Rows:
    result = metrics.breakdown(db, ask.org_id, *_start(db, ask), "previous")
    return [
        {
            "channel": c.channel,
            "orders": c.orders,
            "net_revenue": round(c.net_revenue, 2),
            "ad_spend": round(c.ad_spend, 2),
            "contribution": round(c.contribution, 2),
            "return_on_spend": c.roas,
        }
        for c in result.channels
    ]


def _campaigns(db: Session, ask: Ask) -> Rows:
    return [
        {
            "campaign": c.name,
            "channel": c.channel,
            "budget": round(c.budget, 2),
            "spend": round(c.spend, 2),
            "pace": c.pace,
            "orders": c.orders,
            "net_revenue": round(c.net_revenue, 2),
            "contribution": round(c.contribution, 2),
            "return_on_spend": c.roas,
        }
        for c in marketing.marketing(db, ask.org_id, None).campaigns
    ]


def _anomalies(db: Session, ask: Ask) -> Rows:
    return [
        {
            "subject": a.subject,
            "start": str(a.start),
            "end": str(a.end),
            "actual": round(a.actual, 2),
            "expected": round(a.expected, 2),
            "change": round(a.change, 4),
        }
        for a in anomalies.anomalies(db, ask.org_id).findings
    ]


def _expenses(db: Session, ask: Ask) -> Rows:
    start, end = _start(db, ask)
    return operations.expenses(db, ask.org_id, Period(start=start, end=end))


def _feedback(db: Session, ask: Ask) -> Rows:
    start, end = _start(db, ask)
    rows = db.execute(
        text("""
        select opened_on::text as date, 'support ticket' as kind, message as text,
               null::int as rating
        from support_tickets where org_id = :org and opened_on between :start and :end
        union all
        select r.reviewed_on::text, 'review of ' || p.name, r.body, r.rating
        from product_reviews r join products p on p.org_id = r.org_id and p.id = r.product_id
        where r.org_id = :org and r.reviewed_on between :start and :end
        order by date desc, kind, text limit :limit
        """),
        {"org": ask.org_id, "start": start, "end": end, "limit": ask.limit},
    )
    return [dict(row) for row in rows.mappings()]


def _own(load: Callable[[Session, Ask], Rows]) -> Callable[[Ask], Rows]:
    def run(ask: Ask) -> Rows:
        with org_session(ask.org_id) as db:
            return load(db, ask)[: ask.limit]

    return run


def _connected(provider: str) -> Callable[[Ask], Rows]:
    return lambda ask: service.read(ask.org_id, provider, ask.days, ask.limit)


T, N = "text", "number"
SOURCES: dict[str, Source] = {
    "metrics": Source(
        "Key metrics",
        "Revenue, profit and other headline figures, next to the period before.",
        {"metric": T, "value": N, "before": N, "change": N, "better": T},
        _own(_metrics),
    ),
    "channels": Source(
        "Marketing channels",
        "Orders, revenue, ad spend and contribution by channel.",
        {"channel": T, "orders": N, "net_revenue": N, "ad_spend": N, "contribution": N,
         "return_on_spend": N},
        _own(_channels),
    ),
    "campaigns": Source(
        "Campaigns",
        "Budget, spend and results of recent campaigns, over their whole life.",
        {"campaign": T, "channel": T, "budget": N, "spend": N, "pace": T, "orders": N,
         "net_revenue": N, "contribution": N, "return_on_spend": N},
        _own(_campaigns),
    ),
    "leads": Source(
        "Open leads, scored",
        "Wholesale leads with their predicted chance of being won. After an import, only the "
        "new ones.",
        {"company": T, "email": T, "industry": T, "lead_source": T, "value": N, "win_chance": N,
         "expected_value": N, "reasons": T},
        _own(_leads),
    ),
    "churn": Source(
        "Customers at risk",
        "Customers the churn model expects to lose, by spend at risk.",
        {"customer": T, "email": T, "orders": N, "spend": N, "loss_chance": N,
         "spend_at_risk": N, "reasons": T},
        _own(_churn),
    ),
    "feedback": Source(
        "Customer feedback",
        "Support tickets and reviews, newest first.",
        {"date": T, "kind": T, "text": T, "rating": N},
        _own(_feedback),
    ),
    "anomalies": Source(
        "Unusual expenses and weeks",
        "What stood out in the last year, compared with what was usual.",
        {"subject": T, "start": T, "end": T, "actual": N, "expected": N, "change": N},
        _own(_anomalies),
    ),
    "expenses": Source(
        "Overheads",
        "Expenses by category, for the full months in the period.",
        {"category": T, "amount": N, "months": N},
        _own(_expenses),
    ),
    **{
        key: Source(c.title, c.description, c.fields, _connected(key), provider=key)
        for key, c in CONNECTORS.items()
        if c.read
    },
}  # fmt: skip
