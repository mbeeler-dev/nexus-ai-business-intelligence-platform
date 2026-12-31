"""Customer churn, lead conversion and customer segments: what the models learn from, their
stored versions, and the current predictions.

Every training row describes what was known on a past date, and its answer comes from after that
date. Models are tested on a later period than anything they were trained on.
"""

from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score, log_loss, silhouette_score
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models import AuditLog, ModelVersion, Organization, User
from app.schemas import (
    AtRiskCustomer,
    ChurnOut,
    ClusterScore,
    Evaluation,
    LeadScore,
    LeadScoresOut,
    ModelKind,
    ModelOut,
    ModelVersionOut,
    Period,
    Segment,
    SegmentEvaluation,
    SegmentsOut,
)
from app.services import classifier, metrics
from app.services.classifier import Array
from app.services.forecast import NotEnoughHistory

LOOKBACK = 180
OUTCOME = 90  # Days to wait for the answer: a repeat order, or a lead closing.
SNAPSHOT_STEP = 30
LEAD_TEST_DAYS = 240
MIN_ROWS = 200
MIN_EACH = 30  # Rows of each answer needed in both training and test.


class NotTrained(Exception):
    """The organization has no usable version of this model."""


def _enough(*answers: Array) -> bool:
    return all(len(y) >= MIN_ROWS and min(y.sum(), len(y) - y.sum()) >= MIN_EACH for y in answers)


# --- churn -------------------------------------------------------------------------------------

# Everything is counted as of :cutoff. A delivery time counts only once the parcel has arrived.
# Refunds are left out because the data holds no refund date, so one may lie after the cutoff.
_CUSTOMERS = text("""
with bought as (
    select customer_id, max(order_date) as last_order, count(*) as orders,
           sum(subtotal - discount)::float8 as spend,
           max(delivery_days) filter (where order_date + delivery_days <= :cutoff) as slowest
    from orders where org_id = :org and status <> 'cancelled'
      and order_date > cast(:cutoff as date) - cast(:lookback as int) and order_date <= :cutoff
    group by 1
), tickets as (
    select customer_id, count(*) as tickets from support_tickets
    where org_id = :org and opened_on > cast(:cutoff as date) - cast(:lookback as int)
      and opened_on <= :cutoff
    group by 1
)
select c.id, c.name, c.segment, b.orders::int, b.spend, coalesce(t.tickets, 0)::int as tickets,
       coalesce(b.slowest, 0)::int as slowest,
       (cast(:cutoff as date) - b.last_order)::int as recency,
       (cast(:cutoff as date) - c.acquired_on)::int as tenure,
       not exists (
           select 1 from orders o where o.org_id = :org and o.customer_id = c.id
             and o.status <> 'cancelled' and o.order_date > :cutoff
             and o.order_date <= cast(:cutoff as date) + cast(:outcome as int)
       ) as lost
from bought b join customers c on c.org_id = :org and c.id = b.customer_id
left join tickets t on t.customer_id = c.id order by c.id
""")


def customers_on(db: Session, org_id: int, cutoff: date) -> pd.DataFrame:
    """Everyone who bought in the 180 days before the cutoff, as known on that day."""
    params = {"org": org_id, "cutoff": cutoff, "lookback": LOOKBACK, "outcome": OUTCOME}
    result = db.execute(_CUSTOMERS, params)
    return pd.DataFrame(result.mappings().all(), columns=list(result.keys()))


def _churn_inputs(rows: pd.DataFrame, late_after: int) -> pd.DataFrame:
    x = pd.DataFrame(
        {
            "Days since last order": rows["recency"],
            "Orders in 180 days": rows["orders"],
            "Spend in 180 days": np.log1p(rows["spend"]),
            "Days as a customer": rows["tenure"],
            "Support tickets": rows["tickets"],
            "Slowest delivery": rows["slowest"] > late_after,
        }
    )
    kinds = pd.get_dummies(rows["segment"], prefix="Customer type", prefix_sep="=")
    return x.join(kinds).astype(float)


def _late_after(rows: pd.DataFrame, y: Array) -> int:
    """The delivery time that best separates lost customers, chosen on training rows only."""

    def loss(days: int) -> float:
        x = _churn_inputs(rows, days)
        return float(log_loss(y, classifier.predict(classifier.fit(x, y), x)))

    return min(range(3, 11), key=loss)


def churn_cutoffs(history: Period) -> list[date]:
    """Past dates to learn from, newest first. Each has 180 days before it and 90 after."""
    cutoff = history.end - timedelta(days=OUTCOME)
    dates = []
    while cutoff >= history.start + timedelta(days=LOOKBACK):
        dates.append(cutoff)
        cutoff -= timedelta(days=SNAPSHOT_STEP)
    return dates


def _train_churn(db: Session, org_id: int, history: Period) -> tuple[dict[str, Any], Evaluation]:
    dates = churn_cutoffs(history)
    # The test date's own outcome window must not overlap any window used for training.
    earlier = [d for d in dates if d + timedelta(days=OUTCOME) <= dates[0]]
    if not earlier:
        raise NotEnoughHistory("Predicting lost customers needs about 15 months of orders.")
    snapshots = {d: customers_on(db, org_id, d) for d in dates}
    train, test = pd.concat([snapshots[d] for d in earlier], ignore_index=True), snapshots[dates[0]]
    y, y_test = (f["lost"].to_numpy(dtype=float) for f in (train, test))
    if not _enough(y, y_test):
        raise NotEnoughHistory("Too few customers bought recently to learn who comes back.")

    late = _late_after(train, y)
    evaluation = classifier.evaluate(
        (_churn_inputs(train, late), y),
        (_churn_inputs(test, late), y_test),
        rule=("Days since last order", "Goes by days since the last order alone"),
        trained_on=Period(start=earlier[-1], end=earlier[0]),
        tested_on=Period(
            start=dates[0] + timedelta(days=1), end=dates[0] + timedelta(days=OUTCOME)
        ),
    )
    # The version in use learns from every date, including the one held back for the test.
    everything = pd.concat(snapshots.values(), ignore_index=True)
    y_all = everything["lost"].to_numpy(dtype=float)
    late = _late_after(everything, y_all)
    params = classifier.fit(_churn_inputs(everything, late), y_all)
    return {**params, "late_after": late}, evaluation


def churn(db: Session, org_id: int, limit: int = 25) -> ChurnOut:
    params = _active(db, org_id, "churn").params
    today = metrics.history(db, org_id).end
    rows = customers_on(db, org_id, today)
    if rows.empty:
        raise NotEnoughHistory("Nobody has bought in the last 180 days.")
    x = _churn_inputs(rows, params["late_after"])
    rows["probability"] = classifier.predict(params, x)
    # Half of 180 days of spend is what the customer usually spends in the 90 days predicted.
    rows["at_risk"] = rows["probability"] * rows["spend"] / 2
    top = rows.sort_values("at_risk", ascending=False, kind="stable").head(limit)
    drivers = classifier.explain(
        params,
        x.loc[top.index],
        {
            "Days since last order": top["recency"],
            "Orders in 180 days": top["orders"],
            "Spend in 180 days": top["spend"].map("${:,.0f}".format),
            "Days as a customer": top["tenure"],
            "Support tickets": top["tickets"],
            "Slowest delivery": top["slowest"].map("{} days".format),
            "Customer type": top["segment"],
        },
    )
    return ChurnOut(
        as_of=today,
        outcome_days=OUTCOME,
        customers=len(rows),
        expected_lost=float(rows["probability"].sum()),
        spend_at_risk=float(rows["at_risk"].sum()),
        late_after=params["late_after"],
        rows=[
            AtRiskCustomer(
                customer_id=int(r["id"]),
                name=r["name"],
                orders=int(r["orders"]),
                spend=float(r["spend"]),
                probability=float(r["probability"]),
                spend_at_risk=float(r["at_risk"]),
                drivers=why,
            )
            for (_, r), why in zip(top.iterrows(), drivers, strict=True)
        ],
    )


# --- leads -------------------------------------------------------------------------------------


def _lead_rows(db: Session, org_id: int) -> pd.DataFrame:
    result = db.execute(
        text("""
        select id, company, source, industry, vehicle_count, engagement_visits, created_on,
               status, estimated_value::float8 as value
        from leads where org_id = :org order by created_on, id
        """),
        {"org": org_id},
    )
    return pd.DataFrame(result.mappings().all(), columns=list(result.keys()))


def _lead_inputs(rows: pd.DataFrame) -> pd.DataFrame:
    x = pd.DataFrame(
        {"Site visits": rows["engagement_visits"], "Vehicles": np.log(rows["vehicle_count"])}
    )
    choices: list[pd.DataFrame | pd.Series[Any]] = [
        pd.get_dummies(rows[column], prefix=label, prefix_sep="=")
        for column, label in (("source", "Lead source"), ("industry", "Industry"))
    ]
    return x.join(choices).astype(float)


def _train_leads(db: Session, org_id: int, history: Period) -> tuple[dict[str, Any], Evaluation]:
    rows = _lead_rows(db, org_id)
    # Only leads old enough to have closed. Counting newer ones would favor the quick deals.
    settled = history.end - timedelta(days=OUTCOME)
    split = settled - timedelta(days=LEAD_TEST_DAYS)
    closed = rows[(rows["created_on"] <= settled) & (rows["status"] != "open")]
    x = _lead_inputs(closed)
    y: Array = np.asarray(closed["status"] == "won", dtype=np.float64)
    # On the split date, only leads created 90 days before it had settled.
    old = (closed["created_on"] <= split - timedelta(days=OUTCOME)).to_numpy()
    new = (closed["created_on"] > split).to_numpy()
    if not _enough(y[old], y[new]):
        raise NotEnoughHistory("Scoring leads needs more closed leads, both won and lost.")
    evaluation = classifier.evaluate(
        (x[old], y[old]),
        (x[new], y[new]),
        rule=("Lead source", "Goes by the past win rate of the lead's source"),
        trained_on=Period(start=closed["created_on"].iloc[0], end=split - timedelta(days=OUTCOME)),
        tested_on=Period(start=split + timedelta(days=1), end=settled),
    )
    return classifier.fit(x, y), evaluation


def lead_scores(db: Session, org_id: int) -> LeadScoresOut:
    params = _active(db, org_id, "leads").params
    rows = _lead_rows(db, org_id)
    rows = rows[rows["status"] == "open"]
    if rows.empty:
        return LeadScoresOut(as_of=metrics.history(db, org_id).end, rows=[])
    x = _lead_inputs(rows)
    chances = classifier.predict(params, x)
    drivers = classifier.explain(
        params,
        x,
        {
            "Site visits": rows["engagement_visits"],
            "Vehicles": rows["vehicle_count"],
            "Lead source": rows["source"],
            "Industry": rows["industry"],
        },
    )
    scored = [
        LeadScore(
            lead_id=int(r["id"]),
            company=r["company"],
            source=r["source"],
            industry=r["industry"],
            created_on=r["created_on"],
            value=r["value"],
            probability=float(p),
            expected_value=float(p) * r["value"],
            drivers=why,
        )
        for (_, r), p, why in zip(rows.iterrows(), chances, drivers, strict=True)
    ]
    return LeadScoresOut(
        as_of=metrics.history(db, org_id).end, rows=sorted(scored, key=lambda s: -s.probability)
    )


# --- segments ----------------------------------------------------------------------------------


def _habits(db: Session, org_id: int) -> pd.DataFrame:
    result = db.execute(
        text("""
        select customer_id, ((select max(order_date) from orders where org_id = :org)
                             - max(order_date))::int as recency,
               count(*)::int as orders, sum(subtotal - discount)::float8 as spend
        from orders where org_id = :org and status <> 'cancelled' group by 1 order by 1
        """),
        {"org": org_id},
    )
    return pd.DataFrame(result.mappings().all(), columns=list(result.keys()))


def _segment_name(recency: float, orders: float) -> str:
    pace = "Recent" if recency <= 60 else "Cooling" if recency <= 180 else "Lapsed"
    habit = "one-time" if orders < 2 else "occasional" if orders < 5 else "frequent"
    return f"{pace} {habit} buyers"


def _cluster(z: Array, k: int) -> KMeans:
    return KMeans(k, n_init=10, random_state=classifier.SEED).fit(z)


def _train_segments(
    db: Session, org_id: int, _: Period
) -> tuple[dict[str, Any], SegmentEvaluation]:
    rows = _habits(db, org_id)
    if len(rows) < MIN_ROWS:
        raise NotEnoughHistory(f"Grouping customers needs at least {MIN_ROWS} of them.")
    values = np.log1p(rows[["recency", "orders", "spend"]])
    mean, spread = values.mean(), values.std(ddof=0).replace(0, 1.0)
    z = ((values - mean) / spread).to_numpy(dtype=float)
    halves = np.array_split(np.random.default_rng(classifier.SEED).permutation(len(z)), 2)
    options = []
    for k in range(3, 7):
        model = _cluster(z, k)
        # Two groupings, each learned from half the customers, should agree on all of them.
        first, second = (_cluster(z[half], k).predict(z) for half in halves)
        options.append(
            (
                ClusterScore(
                    groups=k,
                    separation=float(
                        silhouette_score(
                            z,
                            model.labels_,
                            sample_size=min(len(z), 3000),
                            random_state=classifier.SEED,
                        )
                    ),
                    stability=float(adjusted_rand_score(first, second)),
                ),
                model,
            )
        )
    best, model = max(options, key=lambda option: option[0].separation)
    evaluation = SegmentEvaluation(
        customers=len(z),
        chosen=best.groups,
        options=[score for score, _ in options],
        passed=best.stability >= 0.6,
    )
    return {
        "mean": mean.tolist(),
        "spread": spread.tolist(),
        "centers": model.cluster_centers_.tolist(),
    }, evaluation


def segments(db: Session, org_id: int) -> SegmentsOut:
    params = _active(db, org_id, "segments").params
    rows = _habits(db, org_id)
    z = (np.log1p(rows[["recency", "orders", "spend"]]) - params["mean"]) / params["spread"]
    distance = np.linalg.norm(
        z.to_numpy(dtype=float)[:, None] - np.array(params["centers"])[None], axis=2
    )
    result: list[Segment] = []
    total = rows["spend"].sum()
    for _, group in rows.groupby(distance.argmin(axis=1)):
        middle = group[["recency", "orders", "spend"]].median()
        result.append(
            Segment(
                name=_segment_name(middle["recency"], middle["orders"]),
                customers=len(group),
                spend=float(group["spend"].sum()),
                spend_share=float(group["spend"].sum() / total),
                typical_recency=float(middle["recency"]),
                typical_orders=float(middle["orders"]),
                typical_spend=float(middle["spend"]),
            )
        )
    result.sort(key=lambda s: -s.spend)
    seen: dict[str, int] = {}
    for segment in result:
        seen[segment.name] = seen.get(segment.name, 0) + 1
        if seen[segment.name] > 1:
            segment.name += f" {seen[segment.name]}"
    return SegmentsOut(as_of=metrics.history(db, org_id).end, rows=result)


# --- versions ----------------------------------------------------------------------------------

Trainer = Callable[
    [Session, int, Period],
    tuple[dict[str, Any], Evaluation] | tuple[dict[str, Any], SegmentEvaluation],
]
TRAINERS: dict[ModelKind, Trainer] = {
    "churn": _train_churn,
    "leads": _train_leads,
    "segments": _train_segments,
}
PREDICTS: dict[ModelKind, str] = {
    "churn": f"The chance that someone who bought in the last {LOOKBACK} days places no order in "
    f"the next {OUTCOME}.",
    "leads": "The chance that an open wholesale lead is won.",
    "segments": "Which group a customer belongs to, by how recently, how often and how much "
    "they bought.",
}
LIMITS: dict[ModelKind, list[str]] = {
    "churn": [
        "Nobody cancels a store. “Lost” means no order for 90 days, so some of these "
        "customers would still return later.",
        "It finds patterns, not causes. A high score does not prove an offer would keep someone.",
        "Tested on one later period only. Other seasons may be easier or harder.",
        "Refunds are left out, because the data does not say when they happened.",
    ],
    "leads": [
        "Site visits are stored as one total per lead. If some came after a lead was already "
        "decided, the test scores are too good.",
        "It learned from a few hundred closed leads, so the scores carry a wide margin.",
        "It knows nothing about price talks, competitors or who handled the lead.",
    ],
    "segments": [
        "Customers form a gradual range, not sharp groups. Those near a border could sit in "
        "either one.",
        "Groups describe past buying. They predict nothing by themselves.",
    ],
}


def _active(db: Session, org_id: int, kind: ModelKind) -> ModelVersion:
    version = db.scalar(
        select(ModelVersion).where(
            ModelVersion.org_id == org_id,
            ModelVersion.kind == kind,
            ModelVersion.status == "active",
        )
    )
    if version is None:
        raise NotTrained("This model has not been trained on your data yet.")
    return version


def train(db: Session, org_id: int, kind: ModelKind, user: User | None = None) -> ModelVersion:
    """Train a new version. It replaces the one in use only if it passed its test."""
    history = metrics.history(db, org_id)
    # One training run per organization at a time, so version numbers never collide.
    db.execute(select(Organization.id).where(Organization.id == org_id).with_for_update())
    params, evaluation = TRAINERS[kind](db, org_id, history)
    mine = (ModelVersion.org_id == org_id, ModelVersion.kind == kind)
    number = db.scalar(select(func.max(ModelVersion.version)).where(*mine)) or 0
    if evaluation.passed:
        for old in db.scalars(select(ModelVersion).where(*mine, ModelVersion.status == "active")):
            old.status = "retired"
        db.flush()
    version = ModelVersion(
        org_id=org_id,
        kind=kind,
        version=number + 1,
        status="active" if evaluation.passed else "rejected",
        params=params,
        evaluation=evaluation.model_dump(mode="json"),
        data_through=history.end,
        trained_by=user.name if user else "Setup",
    )
    db.add(version)
    db.add(
        AuditLog(
            org_id=org_id,
            user_id=user.id if user else None,
            action="model.train",
            detail={"model": kind, "version": number + 1, "status": version.status},
        )
    )
    db.commit()
    return version


def train_missing(db: Session, org_id: int) -> int:
    """Give a workspace its first version of each model. Returns how many were trained."""
    known = select(ModelVersion.kind).where(ModelVersion.org_id == org_id)
    missing = [kind for kind in TRAINERS if kind not in set(db.scalars(known))]
    for kind in missing:
        train(db, org_id, kind)
    return len(missing)


def describe(db: Session, org_id: int, kind: ModelKind) -> ModelOut:
    versions = db.scalars(
        select(ModelVersion)
        .where(ModelVersion.org_id == org_id, ModelVersion.kind == kind)
        .order_by(ModelVersion.version.desc())
    ).all()
    # With nothing in use, show why the latest attempt was turned down.
    shown = next((v for v in versions if v.status == "active"), versions[0] if versions else None)
    result = shown.evaluation if shown else None
    return ModelOut(
        kind=kind,
        predicts=PREDICTS[kind],
        limitations=LIMITS[kind],
        shown_version=shown.version if shown else None,
        in_use=bool(shown and shown.status == "active"),
        classifier=Evaluation.model_validate(result) if result and kind != "segments" else None,
        segments=SegmentEvaluation.model_validate(result)
        if result and kind == "segments"
        else None,
        versions=[ModelVersionOut.model_validate(v) for v in versions],
    )
