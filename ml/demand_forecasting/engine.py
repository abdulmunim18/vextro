"""Forecast one product's daily demand and say how well that has worked.

By default every product gets the combined forecast: the average of the 28-day
average, the weekday averages and exponential smoothing. Its daily MAE, RMSE and
WAPE are measured on the product's own past windows of ``horizon`` days (each
forecast from the days before it) next to the two baselines: the same weekday
last week and the 28-day average.

With a margin below 1 (``artifacts/demand_forecasting/engine_policy.json``) the
older windows choose a method per product instead, by how far its total for the
window was from the units sold, and only the newest windows report.

``demand_forecasting.benchmark`` measures both on real retail sales; the policy
file records which one it chose and how the safety stock spread is measured.
"""

from __future__ import annotations

import json
import warnings
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np

from demand_forecasting.events import EventCalendar, pakistan_events

ENGINE_VERSION = "demand-engine-v2"
BASELINES = ("last_week", "moving_average")
FALLBACK = "combined"
MIN_TRAIN = 28
BACKTEST_DAYS = 112
MAX_WINDOWS = 8
POLICY_PATH = Path(__file__).resolve().parents[1] / "artifacts" / "demand_forecasting" / "engine_policy.json"
SAFETY_RULES = ("daily", "weekly")
# margin 1: no per-product selection. These are what the benchmark chose.
DEFAULT_POLICY = {"margin": 1.0, "safety_rule": "weekly"}


def _dates(start: date, count: int) -> list[date]:
    return [start + timedelta(days=offset) for offset in range(count)]


def _last_week(values: np.ndarray, start: date, horizon: int, events: EventCalendar) -> np.ndarray:
    return np.resize(values[-7:], horizon)


def _moving_average(values: np.ndarray, start: date, horizon: int, events: EventCalendar) -> np.ndarray:
    return np.full(horizon, values[-28:].mean())


def _historical_mean(values: np.ndarray, start: date, horizon: int, events: EventCalendar) -> np.ndarray:
    return np.full(horizon, values.mean())


def _weekday_mean(values: np.ndarray, start: date, horizon: int, events: EventCalendar) -> np.ndarray:
    recent = values[-56:]
    offset = len(values) - len(recent)
    weekdays = np.array([(start.weekday() + offset + index) % 7 for index in range(len(recent))])
    means = np.array([recent[weekdays == day].mean() if (weekdays == day).any() else recent.mean() for day in range(7)])
    first = (start.weekday() + len(values)) % 7
    return np.array([means[(first + step) % 7] for step in range(horizon)])


def _exponential_smoothing(values: np.ndarray, start: date, horizon: int, events: EventCalendar) -> np.ndarray:
    best_error, best_level = None, float(values.mean())
    for alpha in (0.05, 0.1, 0.2, 0.3, 0.5):
        level = float(values[:7].mean())
        error = 0.0
        for value in values:
            error += (value - level) ** 2
            level += alpha * (value - level)
        if best_error is None or error < best_error:
            best_error, best_level = error, level
    return np.full(horizon, best_level)


def _holt_winters(values: np.ndarray, start: date, horizon: int, events: EventCalendar) -> np.ndarray | None:
    from statsmodels.tsa.holtwinters import ExponentialSmoothing

    recent = values[-365:]
    if np.allclose(recent, recent[0]):
        return None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fitted = ExponentialSmoothing(
            recent, seasonal="add", seasonal_periods=7, initialization_method="estimated"
        ).fit()
        return np.asarray(fitted.forecast(horizon), dtype=float)


def _sarima(values: np.ndarray, start: date, horizon: int, events: EventCalendar) -> np.ndarray | None:
    from statsmodels.tsa.statespace.sarimax import SARIMAX

    recent = values[-182:]  # half a year of weekly cycles; longer fits cost seconds per product
    if np.allclose(recent, recent[0]):
        return None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fitted = SARIMAX(recent, order=(1, 0, 1), seasonal_order=(1, 0, 0, 7), trend="c").fit(
            disp=False, maxiter=50
        )
        return np.asarray(fitted.forecast(horizon), dtype=float)


def _croston(values: np.ndarray, start: date, horizon: int, events: EventCalendar) -> np.ndarray | None:
    """Croston with the Syntetos-Boylan correction, for products that sell rarely."""

    selling = np.flatnonzero(values > 0)
    if len(selling) < 2:
        return None
    alpha = 0.1
    size = float(values[selling].mean())
    interval = len(values) / len(selling)
    previous = selling[0]
    for index in selling[1:]:
        size += alpha * (values[index] - size)
        interval += alpha * ((index - previous) - interval)
        previous = index
    return np.full(horizon, (1 - alpha / 2) * size / interval)


def seasonal_index(
    values: np.ndarray, start: date, horizon: int, events: EventCalendar | None
) -> np.ndarray | None:
    """Recent level x weekday factor x the uplift of each calendar event.

    With ``events=None`` it is the same model without the calendar, which is how
    the value of the calendar is measured.
    """

    dates = _dates(start, len(values) + horizon)
    weekdays = np.array([day.weekday() for day in dates])
    past_weekdays = weekdays[: len(values)]
    flags = {} if events is None else events(dates)
    past = {name: marked[: len(values)] for name, marked in flags.items()}
    used = [name for name, marked in past.items() if marked.sum() >= 7]
    if events is not None and not used:
        return None
    quiet = ~np.logical_or.reduce([past[name] for name in used]) if used else np.ones(len(values), dtype=bool)

    window = slice(-112, None)
    overall = values[window][quiet[window]].mean() if quiet[window].any() else values[window].mean()
    if overall <= 0:
        return np.zeros(horizon)
    factors = np.ones(7)
    for day in range(7):
        chosen = quiet[window] & (past_weekdays[window] == day)
        if chosen.any():
            factors[day] = values[window][chosen].mean() / overall

    recent = np.flatnonzero(quiet)[-28:]
    if len(recent) == 0:
        recent = np.arange(len(values))[-28:]
    expected = np.maximum(factors[past_weekdays], 1e-9)
    level = values[recent].sum() / expected[recent].sum()
    forecast = level * factors[weekdays[len(values) :]]

    baseline = values[quiet].mean() if quiet.any() else 0.0
    for name in used:
        days = int(past[name].sum())
        uplift = values[past[name]].mean() / baseline if baseline > 0 else 1.0
        # Few days of an event are weak evidence, so the uplift is pulled to 1.
        uplift = float(np.clip((days * uplift + 14) / (days + 14), 0.2, 5.0))
        forecast = np.where(flags[name][len(values) :], forecast * uplift, forecast)
    return forecast


def _calendar(values: np.ndarray, start: date, horizon: int, events: EventCalendar) -> np.ndarray | None:
    return seasonal_index(values, start, horizon, events)


def _combined(values: np.ndarray, start: date, horizon: int, events: EventCalendar) -> np.ndarray:
    return np.mean(
        [
            _moving_average(values, start, horizon, events),
            _weekday_mean(values, start, horizon, events),
            _exponential_smoothing(values, start, horizon, events),
        ],
        axis=0,
    )


# name -> (fewest days of history, forecaster). Simpler methods first: ties go to them.
CANDIDATES: dict[str, tuple[int, Callable[..., np.ndarray | None]]] = {
    "last_week": (7, _last_week),
    "moving_average": (7, _moving_average),
    "historical_mean": (7, _historical_mean),
    "weekday_mean": (14, _weekday_mean),
    "exponential_smoothing": (14, _exponential_smoothing),
    "combined": (14, _combined),
    "croston": (28, _croston),
    "calendar": (56, _calendar),
    "holt_winters": (28, _holt_winters),
    "sarima": (56, _sarima),
}


def predict(
    name: str, values: np.ndarray, start: date, horizon: int, events: EventCalendar = pakistan_events
) -> np.ndarray | None:
    """One method's forecast, never negative; None when it cannot be made."""

    minimum, forecaster = CANDIDATES[name]
    if len(values) < minimum:
        return None
    try:
        forecast = forecaster(values, start, horizon, events)
    except (ValueError, np.linalg.LinAlgError, FloatingPointError):
        return None
    if forecast is None or not np.all(np.isfinite(forecast)):
        return None
    return np.maximum(np.asarray(forecast, dtype=float), 0.0)


def windows(length: int, horizon: int) -> list[int]:
    """Start positions of the past windows, oldest first, none overlapping."""

    count = max(2, min(MAX_WINDOWS, BACKTEST_DAYS // horizon))
    origins = [length - horizon * step for step in range(count, 0, -1)]
    return [origin for origin in origins if origin >= MIN_TRAIN]


def split_windows(origins: Sequence[int]) -> tuple[list[int], list[int]]:
    """(windows that choose, windows that report). The newest quarter reports."""

    if not origins:
        return [], []
    held = max(1, len(origins) // 4)
    return list(origins[:-held]), list(origins[-held:])


def choose(total_errors: dict[str, float], margin: float) -> str:
    """The smallest error, if it beats the combined forecast by ``margin``."""

    if margin >= 1 and FALLBACK in total_errors:
        return FALLBACK
    best = min(total_errors, key=lambda name: total_errors[name])
    if FALLBACK in total_errors and total_errors[best] > (1 - margin) * total_errors[FALLBACK]:
        return FALLBACK
    return best


def load_policy() -> dict[str, object]:
    policy = dict(DEFAULT_POLICY)
    if POLICY_PATH.is_file():
        stored = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
        policy["margin"] = float(stored.get("margin", policy["margin"]))
        if stored.get("safety_rule") in SAFETY_RULES:
            policy["safety_rule"] = stored["safety_rule"]
    return policy


def error_spread(window_errors: Sequence[np.ndarray], rule: str) -> float:
    """Per-day forecast error for safety stock to cover, from past windows.

    "daily" takes the root mean square of the daily errors, as if each day were
    independent. "weekly" takes it from the errors of 7-day totals and divides by
    sqrt(7), so that runs of high or low days are counted.
    """

    if rule == "weekly":
        blocks = [
            float(errors[first : first + 7].sum())
            for errors in window_errors
            for first in range(0, len(errors) - 6, 7)
        ]
        if blocks:
            return float(np.sqrt(np.mean(np.square(blocks)) / 7))
    return float(np.sqrt(np.mean(np.concatenate(list(window_errors)) ** 2)))


def error_metrics(actual: np.ndarray, forecast: np.ndarray) -> dict[str, float | None]:
    errors = np.asarray(actual, dtype=float) - np.asarray(forecast, dtype=float)
    sold = float(np.sum(actual))
    return {
        "mae": round(float(np.mean(np.abs(errors))), 4),
        "rmse": round(float(np.sqrt(np.mean(errors**2))), 4),
        "wape": round(float(100 * np.sum(np.abs(errors)) / sold), 2) if sold > 0 else None,
    }


@dataclass(frozen=True)
class DemandForecast:
    method: str
    daily: tuple[float, ...]
    error_spread: float | None
    test_metrics: dict[str, dict[str, float | None]]
    validation_total_error: dict[str, float]
    validation_windows: int
    test_windows: int
    reason: str


def forecast_demand(
    values: Sequence[float],
    start: date,
    horizon: int,
    *,
    forecast_days: int | None = None,
    events: EventCalendar = pakistan_events,
    margin: float | None = None,
    safety_rule: str | None = None,
) -> DemandForecast:
    """Forecast ahead and measure the method on past windows of ``horizon`` days.

    The forecast covers ``forecast_days`` (``horizon`` by default) from the day
    after the series ends. ``margin`` and ``safety_rule`` default to the policy.
    """

    series = tuple(float(value) for value in values)
    if len(series) < 2:
        raise ValueError("At least two days of demand are required.")
    policy = load_policy()
    margin = policy["margin"] if margin is None else margin
    safety_rule = policy["safety_rule"] if safety_rule is None else safety_rule
    days = int(horizon if forecast_days is None else forecast_days)
    return _forecast(series, start, int(horizon), days, events, margin, safety_rule)


@lru_cache(maxsize=512)
def _forecast(
    series: tuple[float, ...],
    start: date,
    horizon: int,
    days: int,
    events: EventCalendar,
    margin: float,
    safety_rule: str,
) -> DemandForecast:
    values = np.array(series)
    origins = windows(len(values), horizon)
    validation, test = split_windows(origins)
    if not validation:
        name = "weekday_mean" if len(values) >= 14 else "moving_average" if len(values) >= 7 else "historical_mean"
        forecast = predict(name, values, start, days, events)
        if forecast is None:
            forecast = np.full(days, values.mean())
            name = "historical_mean"
        return DemandForecast(
            method=name,
            daily=tuple(float(item) for item in forecast),
            error_spread=None,
            test_metrics={},
            validation_total_error={},
            validation_windows=0,
            test_windows=0,
            reason="The history is too short to measure the forecast, so "
            + ("weekday averages are used." if name == "weekday_mean" else "a simple average is used."),
        )

    selecting = margin < 1
    if not selecting:
        # Nothing is chosen from the windows, so all of them can report.
        validation, test = [], origins
    predictions: dict[str, dict[int, np.ndarray]] = {}
    for name in CANDIDATES if selecting else (FALLBACK, *BASELINES):
        made = {origin: predict(name, values[:origin], start, horizon, events) for origin in origins}
        if all(forecast is not None for forecast in made.values()):
            predictions[name] = made
    totals = {
        name: float(np.mean([abs(values[o : o + horizon].sum() - made[o].sum()) for o in validation]))
        for name, made in predictions.items()
        if selecting
    }
    selected = choose(totals, margin) if selecting else FALLBACK
    final = predict(selected, values, start, days, events)
    if final is None:
        selected = "moving_average"
        final = predict(selected, values, start, days, events)

    actual = np.concatenate([values[origin : origin + horizon] for origin in test])
    metrics = {
        name: error_metrics(actual, np.concatenate([predictions[name][origin] for origin in test]))
        for name in dict.fromkeys((selected, *BASELINES))
        if name in predictions
    }
    errors = (
        [values[origin : origin + horizon] - predictions[selected][origin] for origin in origins]
        if selected in predictions
        else None
    )
    if selecting:
        reason = (
            f"Chosen from {len(totals)} methods on {len(validation)} past windows of {horizon} days; "
            f"its error is measured on the {len(test)} windows after them."
        )
    else:
        reason = (
            "The forecast averages the 28-day average, the weekday averages and exponential smoothing. "
            "Choosing a method for each product did not forecast better in tests on retail sales. "
            f"Its error is measured on this product's last {len(test)} windows of {horizon} days."
        )
    return DemandForecast(
        method=selected,
        daily=tuple(float(item) for item in final),
        error_spread=None if errors is None else error_spread(errors, safety_rule),
        test_metrics=metrics,
        validation_total_error={name: round(error, 4) for name, error in totals.items()},
        validation_windows=len(validation),
        test_windows=len(test),
        reason=reason,
    )
