"""Weekly revenue forecast. Several models compete in a rolling backtest and the most
accurate one produces the forecast; the backtest errors also give the uncertainty range."""

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import numpy as np
from numpy.typing import NDArray
from sklearn.linear_model import RidgeCV
from sqlalchemy.orm import Session

from app.schemas import ForecastOut, ForecastPoint, ModelScore
from app.services import metrics

Array = NDArray[np.float64]
HORIZON = 12
ORIGINS = 6
ORIGIN_STEP = 4
YEAR = 365.25 / 7
GROWTH_WEEKS = 4
MIN_WEEKS = 52 + 2 * GROWTH_WEEKS + HORIZON + ORIGIN_STEP * (ORIGINS - 1)


class NotEnoughHistory(Exception):
    pass


def _design(t: Array) -> Array:
    waves = [f(2 * np.pi * k * t / YEAR) for k in (1, 2, 3) for f in (np.sin, np.cos)]
    return np.column_stack([np.ones_like(t), t / YEAR, *waves])


def trend_and_season(history: Array, horizon: int) -> Array:
    n = len(history)
    # log1p keeps a week without sales from breaking the fit.
    coefficients = np.linalg.lstsq(_design(np.arange(n, dtype=float)), np.log1p(history))[0]
    fitted: Array = np.expm1(_design(np.arange(n, n + horizon, dtype=float)) @ coefficients)
    return np.maximum(fitted, 0)


def same_week_last_year(history: Array, horizon: int) -> Array:
    return history[len(history) - 52 : len(history) - 52 + horizon]


def last_year_with_growth(history: Array, horizon: int) -> Array:
    before = history[-52 - GROWTH_WEEKS : -52].sum()
    growth = history[-GROWTH_WEEKS:].sum() / before if before > 0 else 1.0
    grown: Array = same_week_last_year(history, horizon) * growth
    return grown


def learned(history: Array, horizon: int) -> Array:
    """Ridge regression on last year's week and the season. How strongly to hold the weights
    back is chosen by cross-validation inside the history it is given."""
    n = len(history)
    logs = np.log1p(history)
    x = np.column_stack(
        [logs[: n + horizon - 52], _design(np.arange(52, n + horizon, dtype=float))[:, 2:6]]
    )
    known = n - 52
    mean, spread = x[:known].mean(axis=0), np.maximum(x[:known].std(axis=0), 1e-9)
    scaled = (x - mean) / spread
    model = RidgeCV(np.logspace(-1, 3, 9)).fit(scaled[:known], logs[52:])
    predicted: Array = np.expm1(model.predict(scaled[known:]))
    return np.maximum(predicted, 0)


def recent_average(history: Array, horizon: int) -> Array:
    return np.full(horizon, history[-4:].mean())


MODELS: dict[str, tuple[str, Callable[[Array, int], Array]]] = {
    "Trend and season": ("Log-linear trend with three yearly cycles", trend_and_season),
    "Last year with recent growth": (
        "Last year's weeks, scaled by how the last four weeks compare with the year before",
        last_year_with_growth,
    ),
    "Machine learning": ("Ridge regression on last year's week and the season", learned),
    "Same week last year": ("Baseline: repeats the value from 52 weeks ago", same_week_last_year),
    "Recent average": ("Baseline: average of the last four weeks", recent_average),
}


def backtest(history: Array) -> dict[str, tuple[float, Array]]:
    """Forecast from several past dates using only earlier data.

    Returns each model's WAPE (total absolute error / total actual) and actual/forecast ratios.
    """
    results: dict[str, tuple[float, Array]] = {}
    for name, (_, model) in MODELS.items():
        actuals, forecasts = [], []
        for i in range(ORIGINS):
            cut = len(history) - HORIZON - i * ORIGIN_STEP
            actuals.append(history[cut : cut + HORIZON])
            forecasts.append(model(history[:cut], HORIZON))
        actual, predicted = np.concatenate(actuals), np.concatenate(forecasts)
        wape = float(np.abs(actual - predicted).sum() / max(actual.sum(), 1.0))
        results[name] = (wape, actual / np.maximum(predicted, 1.0))
    return results


def forecast(db: Session, org_id: int) -> ForecastOut:
    available = metrics.history(db, org_id)
    rows = metrics.ledger(db, org_id, available)
    weeks = len(rows) // 7
    if weeks < MIN_WEEKS:
        raise NotEnoughHistory(f"The forecast needs {MIN_WEEKS} weeks of sales; found {weeks}.")
    daily = np.array([r["gross_sales"] - r["discounts"] - r["refunds"] for r in rows])
    # Weeks count back from the last day, so the newest week is complete.
    weekly: Array = daily[len(daily) - weeks * 7 :].reshape(weeks, 7).sum(axis=1)

    scores = backtest(weekly)
    best = min(scores, key=lambda name: scores[name][0])
    predicted = MODELS[best][1](weekly, HORIZON)
    low, high = np.quantile(scores[best][1], [0.1, 0.9])

    shown = 39
    points: list[Any] = [
        ForecastPoint(
            week_end=available.end - timedelta(weeks=shown - 1 - i), actual=round(float(v), 2)
        )
        for i, v in enumerate(weekly[-shown:])
    ]
    points += [
        ForecastPoint(
            week_end=available.end + timedelta(weeks=i),
            forecast=round(float(v), 2),
            low=round(float(v * low), 2),
            high=round(float(v * high), 2),
        )
        for i, v in enumerate(predicted, 1)
    ]
    return ForecastOut(
        points=points,
        horizon_weeks=HORIZON,
        horizon_total=round(float(predicted.sum()), 2),
        models=[
            ModelScore(name=n, description=MODELS[n][0], wape=scores[n][0], selected=n == best)
            for n in MODELS
        ],
        backtest_origins=ORIGINS,
        interval_note="The range spans the middle 80% of errors this model made in the backtest.",
        limitations=[
            "Two years of history shows each season only twice.",
            "The model was picked on the same backtest that scores it, so its error is "
            "slightly optimistic.",
            "It knows nothing about planned promotions, price changes or supply problems.",
        ],
    )
