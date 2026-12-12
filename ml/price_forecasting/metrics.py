"""Forecast error metrics (lower is better)."""

from __future__ import annotations

import numpy as np


def _pair(actual, predicted) -> tuple[np.ndarray, np.ndarray]:
    truth = np.asarray(actual, dtype=float)
    estimate = np.asarray(predicted, dtype=float)
    if truth.shape != estimate.shape:
        raise ValueError("actual and predicted must have the same shape")
    return truth, estimate


def mae(actual, predicted) -> float:
    truth, estimate = _pair(actual, predicted)
    return float(np.mean(np.abs(truth - estimate)))


def rmse(actual, predicted) -> float:
    truth, estimate = _pair(actual, predicted)
    return float(np.sqrt(np.mean((truth - estimate) ** 2)))


def wape(actual, predicted) -> float | None:
    """Total absolute error as a percentage of total actual value."""

    truth, estimate = _pair(actual, predicted)
    total = float(np.sum(np.abs(truth)))
    return None if total == 0 else float(np.sum(np.abs(truth - estimate)) / total * 100)


def mape(actual, predicted) -> float | None:
    truth, estimate = _pair(actual, predicted)
    mask = truth != 0
    if not mask.any():
        return None
    return float(np.mean(np.abs((truth[mask] - estimate[mask]) / truth[mask])) * 100)


def smape(actual, predicted) -> float | None:
    truth, estimate = _pair(actual, predicted)
    denominator = (np.abs(truth) + np.abs(estimate)) / 2
    mask = denominator != 0
    if not mask.any():
        return None
    return float(np.mean(np.abs(truth[mask] - estimate[mask]) / denominator[mask]) * 100)


def relative_mae(model_errors, baseline_errors) -> float | None:
    """Model MAE divided by baseline MAE on the same points (<1 beats the baseline).

    Two exact forecasts (for example a constant price) are equal: 1.0.
    """

    model = float(np.sum(np.abs(np.asarray(model_errors, dtype=float))))
    baseline = float(np.sum(np.abs(np.asarray(baseline_errors, dtype=float))))
    if baseline == 0:
        return 1.0 if model == 0 else None
    return model / baseline


def rounded(value: float | None, digits: int = 4) -> float | None:
    if value is None or not np.isfinite(value):
        return None
    return round(float(value), digits)
