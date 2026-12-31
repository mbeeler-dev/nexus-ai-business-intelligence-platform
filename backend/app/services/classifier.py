"""A yes/no predictor: training, honest testing against simple rules, and explanations.

The model that makes predictions is always a logistic regression. It is stored as plain numbers,
so loading a version never runs code (unlike a pickle), and each prediction splits exactly into
the inputs that pushed it up or down. Gradient boosting is trained next to it on every run, only
to show whether a more complex model would do better.
"""

from typing import Any

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

from app.schemas import CalibrationBin, Candidate, Driver, Evaluation, Importance, Period

Array = NDArray[np.float64]
SEED = 7
RESAMPLES = 300


def _input(column: str) -> str:
    """One-hot columns are named "input=choice" and are explained together."""
    return column.split("=")[0]


def fit(x: pd.DataFrame, y: Array) -> dict[str, Any]:
    mean, spread = x.mean(), x.std(ddof=0)
    spread = spread.where(spread > 0, 1.0)
    model = LogisticRegression().fit(((x - mean) / spread).to_numpy(), y)
    return {
        "columns": list(x.columns),
        "mean": mean.tolist(),
        "spread": spread.tolist(),
        "weights": model.coef_[0].tolist(),
        "intercept": float(model.intercept_[0]),
    }


def _pushes(params: dict[str, Any], x: pd.DataFrame) -> pd.DataFrame:
    """How far each column moves each row from the average, in log-odds."""
    # A choice never seen in training has no column, so it counts as none of the known ones.
    known = x.reindex(columns=params["columns"], fill_value=0.0)
    pushes: pd.DataFrame = (known - params["mean"]) / params["spread"] * params["weights"]
    return pushes


def predict(params: dict[str, Any], x: pd.DataFrame) -> Array:
    log_odds = _pushes(params, x).sum(axis=1).to_numpy(dtype=float) + params["intercept"]
    chances: Array = 1 / (1 + np.exp(-log_odds))
    return chances


def explain(
    params: dict[str, Any], x: pd.DataFrame, shown: dict[str, pd.Series], count: int = 3
) -> list[list[Driver]]:
    """The strongest inputs behind each row's prediction. `shown` maps an input to its values."""
    pushes = _pushes(params, x)
    grouped = pushes.T.groupby(_input).sum().T
    names = np.array(grouped.columns)
    result = []
    for i, row in enumerate(grouped.to_numpy(dtype=float)):
        strongest = np.argsort(-np.abs(row))[:count]
        result.append(
            [
                Driver(
                    label=str(names[j]), value=str(shown[names[j]].iloc[i]), effect=float(row[j])
                )
                for j in strongest
            ]
        )
    return result


def _auc(y: Array, p: Array) -> float:
    return float(roc_auc_score(y, p))


def _score(name: str, description: str, y: Array, p: Array, used: bool = False) -> Candidate:
    return Candidate(
        name=name,
        description=description,
        auc=_auc(y, p),
        average_precision=float(average_precision_score(y, p)),
        brier=float(brier_score_loss(y, p)),
        used=used,
    )


def _importance(params: dict[str, Any], x: pd.DataFrame, y: Array) -> list[Importance]:
    """How much the ranking suffers when one input is shuffled between rows."""
    rng = np.random.default_rng(SEED)
    full = _auc(y, predict(params, x))
    result = []
    for name in dict.fromkeys(_input(c) for c in x.columns):
        columns = [c for c in x.columns if _input(c) == name]
        drops = []
        for _ in range(5):
            shuffled = x.copy()
            shuffled[columns] = x[columns].to_numpy()[rng.permutation(len(x))]
            drops.append(full - _auc(y, predict(params, shuffled)))
        result.append(Importance(label=name, auc_drop=max(float(np.mean(drops)), 0.0)))
    return sorted(result, key=lambda i: -i.auc_drop)


def evaluate(
    train: tuple[pd.DataFrame, Array],
    test: tuple[pd.DataFrame, Array],
    *,
    rule: tuple[str, str],
    trained_on: Period,
    tested_on: Period,
) -> Evaluation:
    """Train on the earlier rows and score the later ones. `rule` is (input, description): the
    single input a person would go by, which the model has to beat."""
    (x, y), (x_test, y_test) = train, test
    params = fit(x, y)
    p = predict(params, x_test)

    rule_columns = [c for c in x.columns if _input(c) == rule[0]]
    by_rule = predict(fit(x[rule_columns], y), x_test[rule_columns])
    boosted = HistGradientBoostingClassifier(
        max_iter=150, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=40, random_state=SEED
    ).fit(x.to_numpy(), y)
    average = np.full(len(y_test), y.mean())

    rng = np.random.default_rng(SEED)
    scores: list[float] = []
    gains: list[float] = []
    while len(scores) < RESAMPLES:
        i = rng.integers(0, len(y_test), len(y_test))
        if y_test[i].min() == y_test[i].max():
            continue
        scores.append(_auc(y_test[i], p[i]))
        gains.append(scores[-1] - _auc(y_test[i], by_rule[i]))
    low, high = np.quantile(scores, [0.025, 0.975])
    gain_low, gain_high = np.quantile(gains, [0.025, 0.975])

    candidates = [
        _score("Logistic regression", "Weighs every input", y_test, p, used=True),
        _score(
            "Gradient boosting",
            "Many small decision trees, trained for comparison only",
            y_test,
            boosted.predict_proba(x_test.to_numpy())[:, 1],
        ),
        _score("Simple rule", rule[1], y_test, by_rule),
        _score("Same chance for everyone", "Uses the average of the past", y_test, average),
    ]
    order = np.argsort(-p, kind="stable")
    tenth = order[: max(len(order) // 10, 1)]
    return Evaluation(
        trained_rows=len(y),
        tested_rows=len(y_test),
        trained_on=trained_on,
        tested_on=tested_on,
        base_rate=float(y_test.mean()),
        top_tenth_rate=float(y_test[tenth].mean()),
        candidates=candidates,
        auc_low=float(low),
        auc_high=float(high),
        gain_low=float(gain_low),
        gain_high=float(gain_high),
        calibration=[
            CalibrationBin(
                predicted=float(p[group].mean()),
                actual=float(y_test[group].mean()),
                rows=len(group),
            )
            for group in np.array_split(order[::-1], 5)
        ],
        importance=_importance(params, x_test, y_test),
        # Clearly better than the rule at ranking, and better than the average at probabilities.
        passed=bool(gain_low > 0 and candidates[0].brier < candidates[-1].brier),
    )
