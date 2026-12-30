import numpy as np
import pytest

from app.services.forecast import HORIZON, MODELS, backtest, trend_and_season


def test_forecast_uses_the_most_accurate_model(demo):
    body = demo.get("/api/v1/dashboard/forecast").json()
    ranked = sorted(body["models"], key=lambda model: model["wape"])
    assert ranked[0]["selected"] and not ranked[1]["selected"]
    future = [p for p in body["points"] if p["forecast"] is not None]
    assert len(future) == HORIZON
    assert all(p["low"] <= p["forecast"] <= p["high"] for p in future)
    assert sum(p["forecast"] for p in future) == pytest.approx(body["horizon_total"], abs=0.1)


def test_backtest_never_sees_the_future(monkeypatch):
    history = np.arange(1.0, 105.0)
    seen = []

    def spy(past, horizon):
        seen.append(past[-1])
        return past[-1] + np.arange(1.0, horizon + 1)

    monkeypatch.setitem(MODELS, "Recent average", ("spy", spy))
    # The series grows by one a week, so this model is exact only if each cut lines up.
    assert backtest(history)["Recent average"][0] == 0
    assert max(seen) == len(history) - HORIZON


def test_trend_model_recovers_a_known_pattern():
    t = np.arange(116)
    series = np.exp(10 + 0.002 * t + 0.3 * np.sin(2 * np.pi * t * 7 / 365.25))
    predicted = trend_and_season(series[:104], 12)
    assert predicted == pytest.approx(series[104:], rel=0.01)


def test_short_history_is_refused(rival):
    response = rival.get("/api/v1/dashboard/forecast")
    assert response.status_code == 409
    assert "weeks of sales" in response.json()["detail"]
