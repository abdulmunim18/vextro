"""Price forecasters with one signature: ``f(history, horizon) -> predictions``.

``history`` is a daily price array, oldest first. Predictions are always
positive. Naive (tomorrow = today) stays in every comparison because online
prices change in steps: a model is only useful when it beats it on data it did
not see.
"""

from __future__ import annotations

import warnings
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

Forecaster = Callable[[np.ndarray, int], np.ndarray]

PRICE_FLOOR = 0.01
ARIMA_ORDERS: tuple[tuple[int, int, int], ...] = (
    (0, 1, 0), (1, 1, 0), (0, 1, 1), (1, 1, 1), (2, 1, 0), (2, 1, 2),
    (1, 0, 0), (2, 0, 0), (1, 0, 1), (2, 0, 1),
)


def positive(values) -> np.ndarray:
    array = np.asarray(values, dtype=float)
    return np.where(np.isfinite(array), np.maximum(array, PRICE_FLOOR), PRICE_FLOOR)


def naive(history: np.ndarray, horizon: int) -> np.ndarray:
    """Random walk: every future day equals the last observed price."""

    return positive(np.repeat(float(history[-1]), horizon))


def moving_average(history: np.ndarray, horizon: int, window: int = 7) -> np.ndarray:
    window = max(1, min(window, len(history)))
    return positive(np.repeat(float(np.mean(history[-window:])), horizon))


def seasonal_naive(history: np.ndarray, horizon: int, season: int = 7) -> np.ndarray:
    if len(history) < season:
        return naive(history, horizon)
    tail = np.asarray(history[-season:], dtype=float)
    return positive(np.tile(tail, int(np.ceil(horizon / season)))[:horizon])


def drift(history: np.ndarray, horizon: int, window: int = 28) -> np.ndarray:
    """Last price plus the average daily change over the recent window."""

    recent = np.asarray(history[-window:], dtype=float)
    if len(recent) < 2:
        return naive(history, horizon)
    slope = (recent[-1] - recent[0]) / (len(recent) - 1)
    return positive(recent[-1] + slope * np.arange(1, horizon + 1))


def exponential_smoothing(history: np.ndarray, horizon: int) -> np.ndarray:
    """Holt-Winters without season; simple or damped trend chosen by AIC."""

    from statsmodels.tsa.holtwinters import ExponentialSmoothing

    values = np.asarray(history, dtype=float)
    if len(values) < 8 or np.allclose(values, values[0]):
        return naive(values, horizon)
    logs = np.log(np.maximum(values, PRICE_FLOOR))
    best_aic, best = np.inf, None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for trend, damped in ((None, False), ("add", True), ("add", False)):
            try:
                fit = ExponentialSmoothing(
                    logs, trend=trend, damped_trend=damped, initialization_method="estimated"
                ).fit(optimized=True)
                forecast = np.asarray(fit.forecast(horizon), dtype=float)
            except Exception:
                continue
            aic = float(fit.aic) if np.isfinite(fit.aic) else np.inf
            if aic < best_aic and np.all(np.isfinite(forecast)):
                best_aic, best = aic, np.exp(forecast)
    return naive(values, horizon) if best is None else positive(best)


@dataclass(frozen=True)
class ArimaSpec:
    order: tuple[int, int, int]
    trend: str  # statsmodels trend: "n", "c" (level) or "t" (drift when d=1)

    @property
    def label(self) -> str:
        return f"ARIMA{self.order}" + (" with drift" if self.trend == "t" else "")


def _candidate_specs() -> list[ArimaSpec]:
    specs = []
    for order in ARIMA_ORDERS:
        if order[1] == 0:
            specs.append(ArimaSpec(order, "c"))
        else:
            specs.append(ArimaSpec(order, "n"))
            specs.append(ArimaSpec(order, "t"))
    return specs


def _fit_arima(logs: np.ndarray, spec: ArimaSpec):
    from statsmodels.tsa.arima.model import ARIMA

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return ARIMA(logs, order=spec.order, trend=spec.trend).fit()


def select_arima_spec(history: np.ndarray) -> ArimaSpec | None:
    """Lowest-AIC ARIMA specification on log prices, or None for a flat series."""

    values = np.asarray(history, dtype=float)
    if len(values) < 10 or np.allclose(values, values[0]):
        return None
    logs = np.log(np.maximum(values, PRICE_FLOOR))
    best_aic, best = np.inf, None
    for spec in _candidate_specs():
        try:
            fit = _fit_arima(logs, spec)
        except Exception:
            continue
        if np.isfinite(fit.aic) and fit.aic < best_aic:
            best_aic, best = float(fit.aic), spec
    return best


def arima_forecast(history: np.ndarray, horizon: int, spec: ArimaSpec | None = None) -> np.ndarray:
    values = np.asarray(history, dtype=float)
    spec = spec or select_arima_spec(values)
    if spec is None or np.allclose(values, values[0]):
        return naive(values, horizon)
    try:
        fit = _fit_arima(np.log(np.maximum(values, PRICE_FLOOR)), spec)
        forecast = np.exp(np.asarray(fit.forecast(horizon), dtype=float))
    except Exception:
        return naive(values, horizon)
    if not np.all(np.isfinite(forecast)):
        return naive(values, horizon)
    return positive(forecast)


STATISTICAL_FORECASTERS: dict[str, Forecaster] = {
    "naive": naive,
    "moving_average": moving_average,
    "seasonal_naive": seasonal_naive,
    "drift": drift,
    "exponential_smoothing": exponential_smoothing,
}
