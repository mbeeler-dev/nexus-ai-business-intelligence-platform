"""Unusual expenses and unusual weeks, compared with each series' own recent past.

There are no labels saying which past months were truly wrong, so the detector is tested by
planting changes of a known size and counting how many it finds, next to a simple rule.
"""

from datetime import timedelta
from itertools import groupby

import numpy as np
import pandas as pd
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas import AnomaliesOut, Anomaly, DetectorScore, Period
from app.services import metrics
from app.services.classifier import Array

MONTHS = 6  # Past months an expense is compared with.
NOISE_WEEKS = 26
# How many times the usual variation counts as unusual.
EXPENSE_STRENGTH = 3.0
WEEK_STRENGTH = 2.0
LEAST_SPREAD = 0.02
RECENT_WEEKS = 52
PLANTED_EXPENSE = 0.2
PLANTED_ORDERS = -0.3


def _spread(changes: Array) -> float:
    """Typical size of a deviation. The median keeps past outliers from hiding new ones."""
    return max(1.4826 * float(np.median(np.abs(changes - np.median(changes)))), LEAST_SPREAD)


def expected_expense(amounts: Array, sales: Array, i: int) -> tuple[float, float, bool]:
    """(expected amount, strength of the deviation, whether the expense follows sales)

    An expense is judged as an amount or as a share of sales, whichever was steadier in all the
    months before.
    """
    past = amounts[:i]
    share = past / np.maximum(sales[:i], 1.0)
    follows = bool(share.std() * past.mean() < past.std() * share.mean())
    basis = (share if follows else past)[-MONTHS:]
    middle = float(np.median(basis))
    expected = middle * max(float(sales[i]), 1.0) if follows else middle
    if expected <= 0 or amounts[i] <= 0:
        return expected, 0.0, follows
    strength = np.log(amounts[i] / expected) / _spread(np.log(basis / middle))
    return expected, float(strength), follows


def week_strengths(orders: Array) -> Array:
    """How unusual each week's change from the week before was. Early weeks get 0."""
    changes = np.diff(np.log1p(orders), prepend=np.nan)
    strength = np.zeros(len(orders))
    for i in range(NOISE_WEEKS // 2 + 1, len(orders)):
        strength[i] = changes[i] / _spread(changes[max(1, i - NOISE_WEEKS) : i])
    return strength


def _expense_table(db: Session, org_id: int, history: Period) -> tuple[pd.DataFrame, Array]:
    """Full months only: one row per month, one column per category, with the month's sales."""
    rows = db.execute(
        text("""
        select e.month, e.category, e.amount::float8 as amount,
               coalesce(s.sales, 0)::float8 as sales
        from operating_expenses e left join (
            select date_trunc('month', order_date)::date as month,
                   sum(subtotal - discount) as sales
            from orders where org_id = :org and status <> 'cancelled' group by 1
        ) s on s.month = e.month
        where e.org_id = :org and e.month >= :start
          and e.month + interval '1 month - 1 day' <= :end
        """),
        {"org": org_id, "start": history.start, "end": history.end},
    )
    frame = pd.DataFrame(rows.mappings().all(), columns=["month", "category", "amount", "sales"])
    table = frame.pivot(index="month", columns="category", values="amount").dropna(axis=1)
    sales = frame.groupby("month")["sales"].first().reindex(table.index)
    return table, sales.to_numpy(dtype=float)


def _expense_findings(table: pd.DataFrame, sales: Array) -> list[Anomaly]:
    found = []
    first = max(MONTHS, len(table) - 12)
    for category in table:
        amounts = table[category].to_numpy(dtype=float)
        flags = []
        for i in range(first, len(table)):
            expected, strength, follows = expected_expense(amounts, sales, i)
            if abs(strength) >= EXPENSE_STRENGTH:
                flags.append((i, expected, strength, follows))
        # Months in a row in the same direction are one finding.
        for _, run in groupby(
            enumerate(flags), key=lambda pair: (pair[1][0] - pair[0], pair[1][2] > 0)
        ):
            months = [flag for _, flag in run]
            actual = sum(float(amounts[i]) for i, *_ in months)
            expected = sum(flag[1] for flag in months)
            found.append(
                Anomaly(
                    subject=str(category),
                    start=table.index[months[0][0]],
                    end=(pd.Timestamp(table.index[months[-1][0]]) + pd.offsets.MonthEnd(0)).date(),
                    actual=actual,
                    expected=expected,
                    change=actual / expected - 1,
                    strength=max(abs(flag[2]) for flag in months),
                    unit="currency",
                    basis="its usual share of sales in the 6 months before"
                    if months[0][3]
                    else "its usual amount in the 6 months before",
                )
            )
    return found


def _week_findings(orders: Array, history: Period) -> list[Anomaly]:
    strength = week_strengths(orders)
    found = []
    for i in range(max(1, len(orders) - RECENT_WEEKS), len(orders)):
        if abs(strength[i]) < WEEK_STRENGTH:
            continue
        # Weeks count back from the last day, so the newest one is complete.
        end = history.end - timedelta(days=7 * (len(orders) - 1 - i))
        found.append(
            Anomaly(
                subject="Weekly orders",
                start=end - timedelta(days=6),
                end=end,
                actual=float(orders[i]),
                expected=float(orders[i - 1]),
                change=float(orders[i] / max(orders[i - 1], 1.0) - 1),
                strength=abs(float(strength[i])),
                unit="number",
                basis="the week before",
            )
        )
    return found


def _expense_scores(table: pd.DataFrame, sales: Array) -> list[DetectorScore]:
    caught = {"Detector": 0, "Simple rule": 0}
    flagged = dict(caught)
    tried = 0
    for category in table:
        amounts = table[category].to_numpy(dtype=float)
        for i in range(MONTHS, len(amounts)):
            tried += 1
            planted = amounts.copy()
            planted[i] *= 1 + PLANTED_EXPENSE
            for series, counts in ((amounts, flagged), (planted, caught)):
                counts["Detector"] += abs(expected_expense(series, sales, i)[1]) >= EXPENSE_STRENGTH
                counts["Simple rule"] += abs(series[i] / series[i - 1] - 1) > 0.1
    return [
        DetectorScore(
            name=name,
            description=description,
            test=f"A {PLANTED_EXPENSE:.0%} rise planted in each expense and month",
            planted=tried,
            caught=caught[name] / tried,
            flagged_untouched=flagged[name] / tried,
        )
        for name, description in (
            ("Detector", "Compares with the usual amount or share of sales"),
            ("Simple rule", "Flags any change over 10% from the month before"),
        )
        if tried
    ]


def _week_scores(orders: Array) -> list[DetectorScore]:
    untouched = week_strengths(orders)
    judged = range(NOISE_WEEKS // 2 + 1, len(orders))
    caught = {"Detector": 0, "Simple rule": 0}
    flagged = dict(caught)
    for i in judged:
        # Only the past feeds a week's verdict, so later weeks can be left out.
        planted = orders[: i + 1].copy()
        planted[i] *= 1 + PLANTED_ORDERS
        for series, strength, counts in (
            (orders, untouched[i], flagged),
            (planted, week_strengths(planted)[i], caught),
        ):
            counts["Detector"] += abs(strength) >= WEEK_STRENGTH
            counts["Simple rule"] += abs(series[i] / max(series[i - 1], 1.0) - 1) > 0.2
    return [
        DetectorScore(
            name=name,
            description=description,
            test=f"A {-PLANTED_ORDERS:.0%} drop planted in each week of orders",
            planted=len(judged),
            caught=caught[name] / len(judged),
            flagged_untouched=flagged[name] / len(judged),
        )
        for name, description in (
            ("Detector", "Compares the change from the week before with the usual changes"),
            ("Simple rule", "Flags any change over 20% from the week before"),
        )
    ]


def anomalies(db: Session, org_id: int) -> AnomaliesOut:
    history = metrics.history(db, org_id)
    table, sales = _expense_table(db, org_id, history)
    daily = np.array([r["orders"] for r in metrics.ledger(db, org_id, history)], dtype=float)
    orders = daily[len(daily) % 7 :].reshape(-1, 7).sum(axis=1)
    findings: list[Anomaly] = []
    scores: list[DetectorScore] = []
    if len(table) > MONTHS and len(table.columns):
        findings += _expense_findings(table, sales)
        scores += _expense_scores(table, sales)
    if len(orders) > NOISE_WEEKS:
        findings += _week_findings(orders, history)
        scores += _week_scores(orders)
    return AnomaliesOut(
        period=Period(
            start=max(history.start, history.end - timedelta(days=7 * RECENT_WEEKS - 1)),
            end=history.end,
        ),
        findings=sorted(findings, key=lambda a: a.end, reverse=True),
        scores=scores,
        rule=f"Flagged when the gap is at least {EXPENSE_STRENGTH:.0f} times the usual variation "
        f"for an expense, or {WEEK_STRENGTH:.0f} times for weekly orders.",
        limitations=[
            "These limits were chosen with the same planted test, so its results are slightly "
            "optimistic.",
            "Unusual does not mean wrong. A planned sale or a new hire is flagged too.",
            "After a lasting change, the new level becomes the usual one within a few months.",
            "Periods flagged without a planted change may be real events, so that share is not "
            "purely false alarms.",
        ],
    )
