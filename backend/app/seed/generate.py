"""Reproducible synthetic history for the fictional company Apex Performance Supply.

Same seed, same data. Nothing here describes a real business. Problems planted on purpose, so
the analytics have something true to find (docs/DATASET.md lists them with the evidence):

* Car Audio demand decays through the whole period.
* Paid Social budget grows while its orders and conversion rate fall.
* Two LumaForge headlight kits are refunded far more often from March 2026.
* Delivery slows from August 2026, and late deliveries make customers lapse.
* Best sellers run low on stock while Car Audio is overstocked.
"""

from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd

START, END = date(2024, 12, 1), date(2026, 11, 30)
DAYS = (END - START).days + 1
N_CUSTOMERS, N_PRIOR_CUSTOMERS, N_ORDERS = 10_000, 2_500, 30_000
N_TICKETS, N_REVIEWS, N_LEADS = 6_000, 8_000, 1_200

CHANNELS = ["Paid Search", "Paid Social", "Display", "Email", "Affiliate", "Organic", "Direct"]
CAMPAIGN_CHANNELS = CHANNELS[:5]
ACQUISITION_MIX = np.array([0.26, 0.17, 0.06, 0.03, 0.10, 0.23, 0.15])
MEAN_LIFETIME_DAYS = np.array([420, 170, 200, 560, 300, 580, 620])
CONVERSION = np.array([0.031, 0.013, 0.008, 0.046, 0.028, 0.026, 0.034])

# category: (low price, high price, cost ratio, demand weight, monthly seasonality Jan..Dec)
CATEGORIES: dict[str, tuple[int, int, float, float, list[float]]] = {
    "Brakes": (45, 420, 0.56, 1.3, [0.9, 0.9, 1.1, 1.2, 1.1, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 0.9]),
    "Suspension": (90, 780, 0.6, 0.9, [0.7, 0.8, 1.2, 1.4, 1.3, 1.1, 1, 0.9, 0.9, 0.8, 0.9, 0.8]),
    "Exhaust": (110, 690, 0.58, 0.8, [0.7, 0.8, 1.3, 1.4, 1.3, 1.1, 1.0, 0.9, 0.9, 0.8, 0.9, 0.7]),
    "Intake & Fuel": (60, 340, 0.54, 1, [0.8, 0.9, 1.2, 1.3, 1.2, 1.1, 1, 0.9, 0.9, 0.9, 0.9, 0.8]),
    "Wheels & Tires": (95, 460, 0.7, 1.1, [0.7, 0.8, 1.3, 1.3, 1, 0.9, 0.9, 0.9, 1, 1.4, 1.4, 1]),
    "Lighting": (25, 310, 0.5, 1.0, [1.2, 1.1, 0.9, 0.8, 0.7, 0.7, 0.7, 0.8, 1.0, 1.3, 1.4, 1.3]),
    "Engine Performance": (
        80,
        890,
        0.62,
        0.7,
        [0.8, 0.9, 1.2, 1.3, 1.2, 1.1, 1, 1, 1, 0.9, 0.9, 0.8],
    ),
    "Interior": (20, 260, 0.48, 1.0, [1.1, 1.0, 0.9, 0.9, 0.9, 0.9, 1.0, 1.0, 1.0, 1.0, 1.2, 1.4]),
    "Car Audio": (40, 520, 0.64, 1.25, [1, 1, 1, 1, 1, 1.1, 1.1, 1, 0.9, 0.9, 1.2, 1.3]),
    "Fluids & Care": (9, 75, 0.45, 1.7, [0.9, 0.9, 1.1, 1.2, 1.2, 1.2, 1.1, 1.1, 1, 1, 0.9, 0.8]),
}
PRODUCT_TYPES = {
    "Brakes": ["Ceramic Pad Set", "Slotted Rotor Pair", "Braided Line Kit", "Caliper Rebuild Kit", "Track Pad Set"],
    "Suspension": ["Lowering Springs", "Coilover Kit", "Sway Bar", "Control Arm Set", "Strut Mount Pair"],
    "Exhaust": ["Cat-Back System", "Axle-Back Kit", "Resonator", "Downpipe", "Muffler"],
    "Intake & Fuel": ["Cold Air Intake", "Throttle Body Spacer", "Fuel Pump", "Injector Set", "High-Flow Filter"],
    "Wheels & Tires": ["Alloy Wheel", "All-Season Tire", "Winter Tire", "Performance Tire", "Lug and Spacer Kit"],
    "Lighting": ["LED Headlight Kit", "Fog Lamp Pair", "Tail Light Set", "Light Bar", "Bulb Pack"],
    "Engine Performance": ["Intercooler", "Turbo Kit", "Ignition Coil Set", "ECU Tuner", "Oil Cooler"],
    "Interior": ["Shift Knob", "Floor Mat Set", "Bucket Seat Cover", "Gauge Pod", "Steering Wheel"],
    "Car Audio": ["Head Unit", "Subwoofer", "Door Speaker Pair", "Amplifier", "Wiring Kit"],
    "Fluids & Care": ["Synthetic Oil 5qt", "Brake Fluid", "Coolant", "Detailing Kit", "Ceramic Spray"],
}  # fmt: skip
BRANDS = ["Kestrel", "Torqline", "Veloce", "Ironridge", "Northline", "Halden", "Redshift"]
FAULTY_BRAND = "LumaForge"

FIRST_NAMES = "Alex Sam Jordan Casey Riley Morgan Taylor Jamie Avery Quinn Devon Reese Skyler Drew Kai".split()
LAST_NAMES = "Alvarez Brooks Chen Dawson Ellis Foster Garcia Hughes Ito Jensen Khan Lopez Mbeki Novak Ortiz Patel Reyes Singh Tran Walsh".split()
REGIONS = ["West", "South", "Midwest", "Northeast", "Mountain"]
QUARTER_THEMES = ["Winter Ready", "Spring Build", "Summer Drive", "Fall Tune-Up"]
MESSAGES = {
    "late_delivery": [
        "Order still has not arrived and tracking has not moved in days.",
        "Delivery took much longer than the date I was given at checkout.",
        "I needed this for the weekend. It is late and nobody has replied.",
    ],
    "defect": [
        "One side stopped working after two weeks. I want a refund.",
        "Part arrived with a visible fault and will not mount correctly.",
        "It flickers constantly and throws a warning on the dash.",
    ],
    "fitment": [
        "Will this fit a 2019 hatchback with the sport package?",
        "The bolt pattern does not match what the listing says.",
        "Need help confirming the part number for my car.",
    ],
    "order_change": [
        "Please change the shipping address on my order.",
        "Can I swap the size before it ships?",
        "I ordered two by mistake and need only one.",
    ],
}
REVIEWS = {
    "good": [
        "Fits perfectly and the quality is better than I expected.",
        "Easy install, clear instructions. Would buy again.",
        "Great value. Noticeable improvement on the first drive.",
    ],
    "mixed": [
        "Does the job, but the finish could be better.",
        "Decent part. Instructions were hard to follow.",
        "Works fine so far, took some fiddling to fit.",
    ],
    "bad": [
        "Failed within a month. Disappointed.",
        "Did not fit despite the listing saying it would.",
        "Poor quality for the price, sent it back.",
    ],
    "late": [
        "Product is fine, but shipping took far too long.",
        "Waited over a week past the promised date.",
    ],
}  # fmt: skip


def _day(d: date) -> int:
    return (d - START).days


def _pick(cumulative: np.ndarray[Any, Any], u: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
    """Row-wise weighted choice: one column index per row of cumulative probabilities."""
    picked = (u[:, None] > cumulative).sum(axis=1)
    chosen: np.ndarray[Any, Any] = np.minimum(picked, cumulative.shape[1] - 1)
    return chosen


def generate(seed: int = 42) -> dict[str, pd.DataFrame]:
    """Return one DataFrame per table, with ids counted from 1."""
    rng = np.random.default_rng(seed)
    dates = pd.date_range(START, END)
    day_dates = np.array([START + timedelta(days=i) for i in range(DAYS)])
    months = dates.month.to_numpy()
    progress = np.arange(DAYS) / DAYS
    slow_from, faulty_from = _day(date(2026, 8, 1)), _day(date(2026, 3, 1))

    # --- products -----------------------------------------------------------------------
    rows = []
    for category, (low, high, cost_ratio, _, _) in CATEGORIES.items():
        for i in range(15):
            kind = PRODUCT_TYPES[category][i % 5]
            faulty = category == "Lighting" and i in (0, 5)
            brand = FAULTY_BRAND if faulty else BRANDS[(i * 3 + len(category)) % len(BRANDS)]
            price = round(float(low * (high / low) ** rng.beta(2, 2.6))) + 0.99
            rows.append(
                {
                    "sku": f"{''.join(w[0] for w in category.split() if w != '&')}{category[-1].upper()}-{i + 1:03d}",
                    "name": f"{brand} {kind} {['S1', 'S2', 'Pro'][i // 5]}",
                    "category": category,
                    "brand": brand,
                    "price": price,
                    "unit_cost": round(price * cost_ratio * rng.uniform(0.84, 0.99), 2),
                }
            )
    products = pd.DataFrame(rows)
    faulty_products = np.flatnonzero(products["brand"] == FAULTY_BRAND)

    # --- demand by day ------------------------------------------------------------------
    season = np.array([0.86, 0.88, 1.08, 1.16, 1.1, 1.02, 0.98, 0.95, 0.94, 1.0, 1.12, 1.06])
    weekday = np.array([1.05, 1.0, 0.98, 0.98, 1.0, 0.95, 1.04])
    demand = season[months - 1] * weekday[dates.day_of_week] * (1 + 0.3 * progress)
    demand *= rng.lognormal(0, 0.09, DAYS)
    demand[(months == 11) & (dates.day >= 21)] *= 1.75  # Black Friday to Cyber Monday

    # --- customers ----------------------------------------------------------------------
    n_new = N_CUSTOMERS - N_PRIOR_CUSTOMERS
    acquired = np.concatenate(
        [
            -rng.integers(1, 540, N_PRIOR_CUSTOMERS),
            np.sort(rng.choice(DAYS, n_new, p=demand / demand.sum())),
        ]
    )
    social_fade = 1 - 0.45 * np.clip(acquired / DAYS, 0, 1)
    mix = np.tile(ACQUISITION_MIX, (N_CUSTOMERS, 1))
    mix[:, 1] *= social_fade
    mix /= mix.sum(axis=1, keepdims=True)
    customer_channel = _pick(mix.cumsum(axis=1), rng.random(N_CUSTOMERS))
    segment = rng.choice(["DIY", "Enthusiast", "Garage"], N_CUSTOMERS, p=[0.55, 0.33, 0.12])
    first = rng.choice(FIRST_NAMES, N_CUSTOMERS)
    last = rng.choice(LAST_NAMES, N_CUSTOMERS)
    customers = pd.DataFrame(
        {
            "name": [f"{f} {n}" for f, n in zip(first, last, strict=True)],
            "email": [
                f"{f}.{n}.{i}@example.com".lower()
                for i, (f, n) in enumerate(zip(first, last, strict=True), 1)
            ],
            "region": rng.choice(REGIONS, N_CUSTOMERS, p=[0.27, 0.29, 0.2, 0.16, 0.08]),
            "segment": segment,
            "acquisition_channel": np.array(CHANNELS)[customer_channel],
            "acquired_on": [START + timedelta(days=int(a)) for a in acquired],
        }
    )

    # --- orders: walk the calendar so that a late delivery can make a customer lapse --------
    propensity = rng.gamma(1.6, 1.0, N_CUSTOMERS) * np.where(segment == "Garage", 2.2, 1.0)
    lapses_on = np.maximum(acquired, 0) + rng.exponential(MEAN_LIFETIME_DAYS[customer_channel])
    lapses_on[:N_PRIOR_CUSTOMERS][rng.random(N_PRIOR_CUSTOMERS) < 0.25] = -1
    repeat_weight = (
        demand * (0.75 + 0.45 * progress) * np.where(progress * DAYS > slow_from, 0.58, 1)
    )
    repeats = rng.multinomial(N_ORDERS - n_new, repeat_weight / repeat_weight.sum())
    o_customer, o_day, o_delivery, o_is_first = [], [], [], []
    for d in range(DAYS):
        new = np.flatnonzero(acquired == d)
        active = np.flatnonzero((acquired < d) & (lapses_on > d))
        weights = propensity[active] / propensity[active].sum()
        returning = rng.choice(active, repeats[d], replace=False, p=weights)
        buyers = np.concatenate([new, returning])
        delay = 3.4 * min(1.0, (d - slow_from) / 45) if d >= slow_from else 0
        delivery = 2 + rng.poisson(1.6 + delay, len(buyers))
        annoyed = buyers[(delivery > 6) & (rng.random(len(buyers)) < 0.8)]
        lapses_on[annoyed] = np.minimum(lapses_on[annoyed], d + 10)
        o_customer.append(buyers)
        o_day.append(np.full(len(buyers), d))
        o_delivery.append(delivery)
        o_is_first.append(np.arange(len(buyers)) < len(new))
    order_customer, order_day = np.concatenate(o_customer), np.concatenate(o_day)
    delivery_days, is_first = np.concatenate(o_delivery), np.concatenate(o_is_first)
    n = len(order_day)

    revisit = rng.choice([3, 5, 6], n, p=[0.36, 0.3, 0.34])
    own = is_first | (rng.random(n) < 0.3)
    order_channel = np.where(own, customer_channel[order_customer], revisit)
    cancelled = ~is_first & (rng.random(n) < 0.02)

    # --- campaigns: one per paid or owned channel per quarter ------------------------------
    quarter_starts = [date(2024 + (m + 11) // 12, (m + 11) % 12 + 1, 1) for m in range(0, 24, 3)]
    quarter_ends = [s - timedelta(days=1) for s in quarter_starts[1:]] + [END]
    order_quarter = np.searchsorted([_day(s) for s in quarter_starts], order_day, side="right") - 1
    base_budget = {
        "Paid Search": 23_000, "Paid Social": 13_000, "Display": 7_500, "Email": 2_800, "Affiliate": 7_000,
    }  # fmt: skip
    campaigns = pd.DataFrame(
        [
            {
                "name": f"{QUARTER_THEMES[q % 4]} {s.year if q % 4 else s.year + 1} · {channel}",
                "channel": channel,
                "start_date": s,
                "end_date": e,
                "budget": round(
                    base_budget[channel] * (1 + (0.24 if channel == "Paid Social" else 0.03) * q),
                    -2,
                ),
            }
            for q, (s, e) in enumerate(zip(quarter_starts, quarter_ends, strict=True))
            for channel in CAMPAIGN_CHANNELS
        ]
    )
    has_campaign = order_channel < len(CAMPAIGN_CHANNELS)
    campaign_id = np.where(
        has_campaign, order_quarter * len(CAMPAIGN_CHANNELS) + order_channel + 1, 0
    )

    # --- traffic and ad spend -------------------------------------------------------------
    traffic, spend = [], []
    for c, channel in enumerate(CHANNELS):
        daily_orders = np.bincount(order_day[order_channel == c], minlength=DAYS)
        smooth = pd.Series(daily_orders).rolling(9, center=True, min_periods=1).mean().to_numpy()
        rate = CONVERSION[c] * (1 - 0.35 * progress if channel == "Paid Social" else 1)
        sessions = rng.poisson(np.maximum(smooth, 0.2) / rate)
        traffic.append(
            pd.DataFrame({"visit_date": day_dates, "channel": channel, "sessions": sessions})
        )
        if channel not in CAMPAIGN_CHANNELS:
            continue
        for q, (s, e) in enumerate(zip(quarter_starts, quarter_ends, strict=True)):
            window = slice(_day(s), _day(e) + 1)
            index = q * len(CAMPAIGN_CHANNELS) + c
            share = demand[window] * rng.lognormal(0, 0.1, window.stop - window.start)
            clicks = (sessions[window] * rng.uniform(0.9, 0.98)).astype(int)
            spend.append(
                pd.DataFrame(
                    {
                        "campaign_id": index + 1,
                        "spend_date": day_dates[window],
                        "amount": np.round(
                            share
                            / share.sum()
                            * campaigns["budget"][index]
                            * rng.uniform(0.94, 1.0),
                            2,
                        ),
                        "impressions": (clicks / rng.uniform(0.012, 0.03)).astype(int),
                        "clicks": clicks,
                    }
                )
            )

    # --- order lines ----------------------------------------------------------------------
    lines = np.minimum(1 + rng.poisson(0.55, n), 4)
    item_order = np.repeat(np.arange(n), lines)
    category_weights = np.array(
        [[spec[3] * spec[4][m - 1] for spec in CATEGORIES.values()] for m in months]
    )
    audio = list(CATEGORIES).index("Car Audio")
    category_weights[:, audio] *= 1 - 0.68 * progress
    category_cdf = (category_weights / category_weights.sum(axis=1, keepdims=True)).cumsum(axis=1)
    item_category = _pick(category_cdf[order_day[item_order]], rng.random(len(item_order)))
    popularity = rng.dirichlet(np.full(15, 1.4), len(CATEGORIES))
    lighting = list(CATEGORIES).index("Lighting")
    popularity[lighting, [0, 5]] = [0.17, 0.14]
    popularity /= popularity.sum(axis=1, keepdims=True)
    item_product = item_category * 15 + _pick(
        popularity.cumsum(axis=1)[item_category], rng.random(len(item_order))
    )
    quantity = 1 + (rng.random(len(item_order)) < 0.12)
    unit_price = products["price"].to_numpy()[item_product]
    cost_inflation = 1 + 0.045 * progress[order_day[item_order]]
    unit_cost = np.round(products["unit_cost"].to_numpy()[item_product] * cost_inflation, 2)
    order_items = pd.DataFrame(
        {
            "order_id": item_order + 1,
            "product_id": item_product + 1,
            "quantity": quantity,
            "unit_price": unit_price,
            "unit_cost": unit_cost,
        }
    )

    subtotal = np.round(np.bincount(item_order, quantity * unit_price, minlength=n), 2)
    discount_rate = rng.choice([0, 0.1, 0.15], n, p=[0.72, 0.2, 0.08])
    black_friday = (months[order_day] == 11) & (dates.day.to_numpy()[order_day] >= 21)
    discount_rate[black_friday & (rng.random(n) < 0.7)] = 0.18
    discount = np.round(subtotal * discount_rate, 2)
    item_is_faulty = np.isin(item_product, faulty_products) & (order_day[item_order] >= faulty_from)
    has_faulty = np.bincount(item_order, item_is_faulty, minlength=n) > 0
    refunded = ~cancelled & (rng.random(n) < np.where(has_faulty, 0.27, 0.035))
    refund_share = np.where(rng.random(n) < 0.75, 1.0, 0.5)
    refund = np.where(refunded, np.round((subtotal - discount) * refund_share, 2), 0.0)
    orders = pd.DataFrame(
        {
            "customer_id": order_customer + 1,
            "campaign_id": pd.array(np.where(has_campaign, campaign_id, -1), dtype="Int64"),
            "channel": np.array(CHANNELS)[order_channel],
            "order_date": day_dates[order_day],
            "status": np.select([cancelled, refunded], ["cancelled", "refunded"], "completed"),
            "subtotal": subtotal,
            "discount": discount,
            "refund_amount": refund,
            "delivery_days": pd.array(np.where(cancelled, -1, delivery_days), dtype="Int64"),
        }
    )
    orders["campaign_id"] = orders["campaign_id"].mask(~has_campaign)
    orders["delivery_days"] = orders["delivery_days"].mask(cancelled)

    # --- support tickets, reviews ------------------------------------------------------------
    late = delivery_days > 6
    ticket_weight = (0.4 + 6 * late + 7 * refunded) * ~cancelled
    ticketed = np.sort(
        rng.choice(n, N_TICKETS, replace=False, p=ticket_weight / ticket_weight.sum())
    )
    topic = np.select(
        [late[ticketed], refunded[ticketed], rng.random(N_TICKETS) < 0.6],
        ["late_delivery", "defect", "fitment"],
        "order_change",
    )
    opened = np.minimum(order_day[ticketed] + rng.integers(2, 13, N_TICKETS), DAYS - 1)
    tickets = pd.DataFrame(
        {
            "customer_id": order_customer[ticketed] + 1,
            "order_id": ticketed + 1,
            "opened_on": day_dates[opened],
            "topic": topic,
            "message": [str(rng.choice(MESSAGES[t])) for t in topic],
            "resolution_hours": pd.array(
                rng.gamma(2, 9 + 9 * (opened >= slow_from)).astype(int) + 1, dtype="Int64"
            ),
        }
    )
    tickets["resolution_hours"] = tickets["resolution_hours"].mask(opened >= DAYS - 4)

    reviewable = np.flatnonzero(~cancelled[item_order])
    reviewed = np.sort(rng.choice(reviewable, N_REVIEWS, replace=False))
    r_order = item_order[reviewed]
    mean_rating = 4.4 - 2.0 * item_is_faulty[reviewed] - 1.1 * late[r_order]
    rating = np.clip(np.round(rng.normal(mean_rating, 0.85)), 1, 5).astype(int)
    tone = np.select(
        [late[r_order] & (rating < 5), rating >= 4, rating == 3], ["late", "good", "mixed"], "bad"
    )
    reviews = pd.DataFrame(
        {
            "customer_id": order_customer[r_order] + 1,
            "product_id": item_product[reviewed] + 1,
            "reviewed_on": day_dates[
                np.minimum(order_day[r_order] + rng.integers(5, 30, N_REVIEWS), DAYS - 1)
            ],
            "rating": rating,
            "body": [str(rng.choice(REVIEWS[t])) for t in tone],
        }
    )

    # --- wholesale leads ------------------------------------------------------------------
    lead_day = np.sort(rng.integers(0, DAYS, N_LEADS))
    source = rng.choice(
        ["Website form", "Trade show", "Referral", "Outbound"], N_LEADS, p=[0.45, 0.15, 0.15, 0.25]
    )
    industry = rng.choice(
        ["Repair garage", "Fleet operator", "Dealership", "Motorsport team"], N_LEADS
    )
    vehicles = np.maximum(2, rng.lognormal(3, 0.9, N_LEADS)).astype(int)
    visits = rng.poisson(4, N_LEADS)
    score = -2.9 + 0.28 * visits + 1.1 * (source == "Referral") - 0.8 * (source == "Outbound")
    score += 0.35 * np.log(vehicles) - 0.4 * (industry == "Dealership")
    won = rng.random(N_LEADS) < 1 / (1 + np.exp(-score))
    close_day = lead_day + rng.integers(7, 75, N_LEADS)
    is_open = close_day >= DAYS
    leads = pd.DataFrame(
        {
            "company": [f"{rng.choice(LAST_NAMES)} {i.split()[-1].title()} {k}" for k, i in enumerate(industry, 1)],
            "contact_email": [f"buyer{k}@example.com" for k in range(1, N_LEADS + 1)],
            "source": source,
            "industry": industry,
            "vehicle_count": vehicles,
            "engagement_visits": visits,
            "created_on": day_dates[lead_day],
            "status": np.select([is_open, won], ["open", "won"], "lost"),
            "closed_on": [None if o else day_dates[c] for o, c in zip(is_open, np.minimum(close_day, DAYS - 1), strict=True)],
            "estimated_value": np.round(vehicles * rng.uniform(60, 160, N_LEADS), 2),
        }
    )  # fmt: skip

    # --- operating expenses ------------------------------------------------------------------
    month_index = (dates.year.to_numpy() - START.year) * 12 + months - START.month
    kept = ~cancelled
    month_sales = np.bincount(
        month_index[order_day[kept]], (subtotal - discount)[kept], minlength=24
    )
    expense_rows = []
    for m in range(24):
        month = date(START.year + (m + 11) // 12, (m + 11) % 12 + 1, 1)
        sales = float(month_sales[m])
        for expense, amount in {
            "Payroll": 34_000 + 4_500 * (m >= 9) + 3_500 * (m >= 17),
            "Shipping": sales * (0.062 + 0.018 * (m >= 20)),
            "Warehousing": 8_600 + 60 * m,
            "Payment processing": sales * 0.029,
            "Software": 3_100 + 85 * m,
            "Insurance and admin": 4_300,
        }.items():
            noise = 1.0 if expense in ("Payroll", "Payment processing") else rng.uniform(0.96, 1.04)
            expense_rows.append(
                {"month": month, "category": expense, "amount": round(amount * noise, 2)}
            )

    # --- inventory: cover is measured against the last 60 days of sales ------------------------
    recent = (order_day[item_order] >= DAYS - 60) & ~cancelled[item_order]
    velocity = np.bincount(item_product[recent], quantity[recent], minlength=150) / 60
    cover = np.clip(rng.normal(62, 14, 150), 35, 110)
    revenue_rank = np.argsort(-velocity * products["price"].to_numpy())
    cover[revenue_rank[:6]] = rng.uniform(4, 9, 6)
    cover[products["category"] == "Car Audio"] = rng.uniform(210, 380, 15)
    lead_time = rng.integers(10, 29, 150)
    inventory = pd.DataFrame(
        {
            "product_id": np.arange(1, 151),
            "on_hand": np.ceil(np.maximum(velocity, 0.03) * cover).astype(int),
            "reorder_point": np.ceil(velocity * lead_time * 1.3).astype(int),
            "lead_time_days": lead_time,
            "counted_on": END,
        }
    )

    decisions = pd.DataFrame(
        [
            ("Raise Paid Social budget again for fall", "Goal was to rebuild new-customer volume before the holiday season.", date(2026, 8, 28), "Dana Whitlock"),
            ("Move ground shipping to a lower-rate carrier", "The quoted rate was 9% lower per parcel than the previous carrier.", date(2026, 7, 22), "Marcus Oyelaran"),
            ("Add a warehouse shift lead", "Order volume passed the level one lead could cover in peak weeks.", date(2026, 5, 4), "Dana Whitlock"),
            ("Expand the LumaForge headlight range", "Lighting was the fastest-growing category through winter.", date(2026, 2, 12), "Priya Raman"),
        ],
        columns=["title", "rationale", "decided_on", "decided_by"],
    )  # fmt: skip

    return {
        "products": products,
        "inventory": inventory,
        "campaigns": campaigns,
        "ad_spend": pd.concat(spend, ignore_index=True),
        "daily_traffic": pd.concat(traffic, ignore_index=True),
        "customers": customers,
        "orders": orders,
        "order_items": order_items,
        "support_tickets": tickets,
        "product_reviews": reviews,
        "leads": leads,
        "operating_expenses": pd.DataFrame(expense_rows),
        "decisions": decisions,
    }
