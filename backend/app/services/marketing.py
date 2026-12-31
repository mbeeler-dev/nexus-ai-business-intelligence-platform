"""Campaign results, budget pacing, and what more ad spend would probably return."""

from datetime import date, timedelta
from typing import Literal

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas import CampaignRow, MarketingOut, Period, SpendResponse
from app.services import metrics
from app.services.classifier import Array

RECENT_WEEKS = 13
MIN_WEEKS = 40
BLOCK = 4  # Weeks resampled together, because neighboring weeks resemble each other.
RESAMPLES = 400

_CAMPAIGNS = text("""
with sales as (
    select o.campaign_id, count(*) as orders,
           sum(o.subtotal - o.discount - o.refund_amount) as revenue, sum(c.cogs) as cogs
    from orders o join (
        select order_id, sum(quantity * unit_cost) as cogs from order_items
        where org_id = :org group by 1
    ) c on c.order_id = o.id
    where o.org_id = :org and o.status <> 'cancelled' and o.order_date <= :end group by 1
), ads as (
    select campaign_id, sum(amount) as spend from ad_spend
    where org_id = :org and spend_date <= :end group by 1
)
select c.id, c.name, c.channel, c.start_date, c.end_date, c.budget::float8 as budget,
       coalesce(spend, 0)::float8 as spend, coalesce(orders, 0)::int as orders,
       coalesce(revenue, 0)::float8 as revenue, coalesce(cogs, 0)::float8 as cogs
from campaigns c left join sales on sales.campaign_id = c.id left join ads on ads.campaign_id = c.id
where c.org_id = :org and c.start_date <= :end and c.end_date > cast(:end as date) - 365
order by c.start_date desc, c.budget desc
""")

# Weeks count back from the last day, so week 0 is always complete.
_WEEKS = text("""
with sales as (
    select o.channel, (:end - o.order_date) / 7 as week, count(*) as orders,
           sum(o.subtotal - o.discount - o.refund_amount - c.cogs) as profit
    from orders o join (
        select order_id, sum(quantity * unit_cost) as cogs from order_items
        where org_id = :org group by 1
    ) c on c.order_id = o.id
    where o.org_id = :org and o.status <> 'cancelled' and o.order_date <= :end group by 1, 2
), ads as (
    select c.channel, (:end - s.spend_date) / 7 as week, sum(s.amount) as spend
    from ad_spend s join campaigns c on c.id = s.campaign_id and c.org_id = s.org_id
    where s.org_id = :org and s.spend_date <= :end group by 1, 2
)
select channel, week::int as week, coalesce(orders, 0)::float8 as orders,
       coalesce(profit, 0)::float8 as profit, coalesce(spend, 0)::float8 as spend
from sales full join ads using (channel, week)
""")


def _pace(row: CampaignRow) -> Literal["on track", "over", "under", "ended"]:
    if row.elapsed >= 1:
        return "ended"
    ratio = row.projected_spend / row.budget if row.budget else 1.0
    return "over" if ratio > 1.1 else "under" if ratio < 0.9 else "on track"


def campaigns(db: Session, org_id: int, end: date) -> list[CampaignRow]:
    result = []
    for r in db.execute(_CAMPAIGNS, {"org": org_id, "end": end}).mappings():
        length = (r["end_date"] - r["start_date"]).days + 1
        elapsed = min((end - r["start_date"]).days + 1, length) / length
        row = CampaignRow(
            id=r["id"],
            name=r["name"],
            channel=r["channel"],
            start=r["start_date"],
            end=r["end_date"],
            budget=r["budget"],
            spend=r["spend"],
            elapsed=elapsed,
            projected_spend=r["spend"] / elapsed,
            pace="ended",
            orders=r["orders"],
            net_revenue=r["revenue"],
            contribution=r["revenue"] - r["cogs"] - r["spend"],
            roas=r["revenue"] / r["spend"] if r["spend"] else None,
        )
        row.pace = _pace(row)
        result.append(row)
    return result


def _response(orders: Array, spend: Array, demand: Array) -> tuple[float, float, float]:
    """How orders move with spend: a value of 0.3 means 10% more spend brings about 3% more
    orders. Orders from channels without ads stand in for overall demand, so that a busy season
    is not credited to the ads. Returns the estimate and its 90% range."""
    y = np.log1p(orders)
    x = np.column_stack([np.ones(len(y)), np.log(spend), np.log1p(demand)])

    def slope(index: NDArray[np.int64]) -> float:
        return float(np.linalg.lstsq(x[index], y[index])[0][1])

    rng = np.random.default_rng(7)
    starts = rng.integers(0, len(y) - BLOCK + 1, (RESAMPLES, len(y) // BLOCK))
    slopes = [slope((s[:, None] + np.arange(BLOCK)).ravel()) for s in starts]
    low, high = np.quantile(slopes, [0.05, 0.95])
    return slope(np.arange(len(y))), float(low), float(high)


def spend_response(db: Session, org_id: int, end: date) -> list[SpendResponse]:
    rows = pd.DataFrame(
        db.execute(_WEEKS, {"org": org_id, "end": end}).mappings().all(),
        columns=["channel", "week", "orders", "profit", "spend"],
    )
    if rows.empty:
        return []
    table = rows.pivot(index="week", columns="channel").fillna(0.0)
    # The oldest week may be cut short.
    table = table.loc[table.index < table.index.max()]
    advertised = [c for c in table["spend"] if table["spend"][c].sum() > 0]
    demand = table["orders"].drop(columns=advertised).sum(axis=1)
    result = []
    for channel in advertised:
        active = table["spend"][channel] > 0
        if active.sum() < MIN_WEEKS:
            continue
        slope, low, high = _response(
            table["orders"][channel][active].to_numpy(),
            table["spend"][channel][active].to_numpy(),
            demand[active].to_numpy(),
        )
        recent = table.index < RECENT_WEEKS
        spend = float(table["spend"][channel][recent].sum())
        if not spend:
            continue
        average = float(table["profit"][channel][recent].sum()) / spend
        # The next dollar returns the average dollar's profit times the response.
        ends = sorted((low * average, high * average))
        result.append(
            SpendResponse(
                channel=channel,
                weeks=int(active.sum()),
                recent_spend=spend,
                average_return=average,
                next_dollar=slope * average,
                low=ends[0],
                high=ends[1],
                verdict="room to grow"
                if ends[0] > 1
                else "past the useful level"
                if ends[1] < 1
                else "unclear",
            )
        )
    return sorted(result, key=lambda r: -r.next_dollar)


def marketing(db: Session, org_id: int, end: date | None) -> MarketingOut:
    available = metrics.history(db, org_id)
    last = metrics.resolve_period(available, None, end).end
    return MarketingOut(
        as_of=last,
        history=available,
        recent=Period(start=last - timedelta(days=7 * RECENT_WEEKS - 1), end=last),
        campaigns=campaigns(db, org_id, last),
        response=spend_response(db, org_id, last),
        limitations=[
            "This is a pattern in past weeks, not an experiment. If budgets were moved for a "
            "reason that also moved sales, part of that is counted as the ad's effect.",
            "Orders count for the channel of the visit that ended in the purchase, so an ad that "
            "led to a later visit gets no credit.",
            "To know for certain, hold back one channel's budget in some regions and compare.",
        ],
    )
