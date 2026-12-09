"""Backtest, choose and apply a price forecasting model.

For each series, forecast origins near its end are split in time: earlier
origins choose the model (validation) and later ones report its error (test).
No validation target day is also a test target day, and a model at an origin
only sees prices before that origin (the ARIMA order is chosen on the data
before the first origin).

Selection is pooled over all series passed in. A model is used only if it is
clearly more accurate than the naive "price stays the same" forecast (see
``REQUIRED_IMPROVEMENT``); otherwise the naive baseline is returned and
flagged as such.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from price_forecasting import metrics
from price_forecasting.forecasters import (
    STATISTICAL_FORECASTERS,
    ArimaSpec,
    arima_forecast,
    naive,
    select_arima_spec,
)
from price_forecasting.series import DailySeries
from shared.model_cache import cached, file_stamp

ENGINE_VERSION = "price-engine-v2"
LSTM_DIR = Path(__file__).resolve().parents[1] / "artifacts" / "price_forecasting" / "lstm"

MIN_TRAIN_DAYS = 14
MIN_BACKTEST_DAYS = 7
MAX_BACKTEST_HORIZON = 30
TEST_ORIGINS = 3
VALIDATION_ORIGINS = 12
# A model replaces the last-price forecast only if its validation error is at
# least 5% lower and the improvement holds in almost all bootstrap resamples.
# Thresholds were chosen on simulated random-walk, step and trend series.
REQUIRED_IMPROVEMENT = 0.95
REQUIRED_CERTAINTY = 0.95
# No forecast may leave the history's low/high by more than this fraction.
PRICE_BAND = 0.30
BASELINE = "naive"
ENSEMBLE = "arima_lstm_ensemble"

MODEL_LABELS = {
    "naive": "Last price (baseline)",
    "moving_average": "7-day moving average",
    "seasonal_naive": "Same day last week",
    "drift": "Recent trend (drift)",
    "exponential_smoothing": "Exponential smoothing",
    "arima": "ARIMA",
    "lstm": "LSTM",
    ENSEMBLE: "ARIMA + LSTM",
}


class InsufficientHistory(ValueError):
    """The series is too short to backtest a forecast."""


def load_lstm(directory: Path | None = None):
    """The saved global LSTM, or None when it or PyTorch is not available."""

    from price_forecasting import lstm

    folder = directory or LSTM_DIR
    stamps = (file_stamp(folder / "model.json"), file_stamp(folder / "model.pt"))
    if any(stamp is None for stamp in stamps) or not lstm.is_available():
        return None
    return cached(("price_lstm", stamps), lambda: lstm.GlobalLstm.load(folder))


CONFIDENCE_CALCULATION = (
    "confidence = round(clip(1 - test_sMAPE / 100, 0, 1), 4), where test_sMAPE is the chosen "
    "model's error on this product's own test windows. The label is high for at most 3% error "
    "over at least 28 test days, medium for at most 10% over at least 14 days, otherwise low; "
    "low if the price never changed; at most medium beyond the tested number of days. "
    "It is not a probability."
)


def confidence(item: "SeriesForecast", horizon: int) -> tuple[float, str]:
    """(score, low|medium|high); see ``CONFIDENCE_CALCULATION``."""

    smape = float(item.test_metrics[item.selected_model]["smape"] or 0.0)
    score = round(min(1.0, max(0.0, 1 - smape / 100)), 4)
    if item.price_changes == 0 or item.test_days < 14 or smape > 10:
        return score, "low"
    if item.test_days < 28 or smape > 3 or item.backtest_horizon < horizon:
        return score, "medium"
    return score, "high"


def minimum_days(horizon: int) -> int:
    """Shortest series that can be backtested for a forecast of ``horizon`` days."""

    return MIN_TRAIN_DAYS + 2 * min(horizon, MIN_BACKTEST_DAYS)


def backtest_horizon(length: int, horizon: int) -> int:
    """Backtest window for a series of this length, or 0 when it is too short."""

    window = min(horizon, MAX_BACKTEST_HORIZON, (length - MIN_TRAIN_DAYS) // 2)
    return window if window >= min(horizon, MIN_BACKTEST_DAYS) else 0


def backtest_origins(length: int, window: int) -> tuple[list[int], list[int]]:
    """(validation, test) origins; no validation target day is a test target day."""

    if window < 1 or length < MIN_TRAIN_DAYS + 2 * window:
        return [], []
    step = max(1, window // 2)
    last = length - window
    test = sorted(
        origin
        for origin in (last - step * k for k in range(TEST_ORIGINS))
        if origin - window >= MIN_TRAIN_DAYS
    )
    validation = []
    origin = test[0] - window
    while origin >= MIN_TRAIN_DAYS and len(validation) < VALIDATION_ORIGINS:
        validation.append(origin)
        origin -= step
    return sorted(validation), test


def bounded(predictions, history: np.ndarray) -> np.ndarray:
    """Keep a forecast within ``PRICE_BAND`` of the prices actually observed."""

    low = float(np.min(history)) * (1 - PRICE_BAND)
    high = float(np.max(history)) * (1 + PRICE_BAND)
    return np.clip(np.asarray(predictions, dtype=float), low, high)


@dataclass
class _Record:
    key: str
    split: str
    origin: int
    model: str
    actual: np.ndarray
    predicted: np.ndarray


@dataclass
class SeriesForecast:
    key: str
    selected_model: str
    model_label: str
    arima_order: tuple[int, int, int] | None
    is_baseline: bool
    dates: list[date]
    predictions: list[float]
    lower: list[float] | None
    upper: list[float] | None
    alternatives: dict[str, list[float]]
    test_metrics: dict[str, dict[str, float | int | None]]
    backtest_horizon: int
    validation_origins: int
    test_origins: int
    test_days: int
    price_changes: int
    interval_coverage: float | None


@dataclass
class BatchForecast:
    selected_model: str
    selection_reason: str
    validation_relative_mae: dict[str, float | None]
    pooled_test: dict[str, dict[str, float | int | None]]
    ensemble_weights: dict[str, float]
    interval_coverage: float | None
    lstm_used: bool
    series: dict[str, SeriesForecast]
    skipped: dict[str, str] = field(default_factory=dict)


def _score(records: list[_Record], baseline: dict[tuple[str, int], np.ndarray]) -> dict[str, float | int | None]:
    actual = np.concatenate([record.actual for record in records])
    predicted = np.concatenate([record.predicted for record in records])
    last_price = np.concatenate([baseline[(record.key, record.origin)] for record in records])
    model_errors, baseline_errors = actual - predicted, actual - last_price
    if len({record.key for record in records}) > 1:
        # Pooling series: scale by price so cheap and expensive items count equally.
        model_errors, baseline_errors = model_errors / actual, baseline_errors / actual
    return {
        "points": int(len(actual)),
        "mae": metrics.rounded(metrics.mae(actual, predicted), 2),
        "rmse": metrics.rounded(metrics.rmse(actual, predicted), 2),
        "wape": metrics.rounded(metrics.wape(actual, predicted), 2),
        "mape": metrics.rounded(metrics.mape(actual, predicted), 2),
        "smape": metrics.rounded(metrics.smape(actual, predicted), 2),
        "relative_mae": metrics.rounded(metrics.relative_mae(model_errors, baseline_errors), 4),
    }


def _model_predictions(
    histories: list[np.ndarray],
    horizon: int,
    specs: list[ArimaSpec | None],
    lstm,
) -> dict[str, list[np.ndarray]]:
    output = {
        name: [forecaster(history, horizon) for history in histories]
        for name, forecaster in STATISTICAL_FORECASTERS.items()
    }
    output["arima"] = [
        arima_forecast(history, horizon, spec) if spec is not None else naive(history, horizon)
        for history, spec in zip(histories, specs)
    ]
    if lstm is not None and histories:
        output["lstm"] = list(lstm.predict_many(histories, horizon))
    return {
        name: [bounded(values, history) for values, history in zip(rows, histories)]
        for name, rows in output.items()
    }


def _ensemble_weights(validation_scores: dict[str, float | None]) -> dict[str, float]:
    """Inverse validation error of ARIMA and LSTM (equal weights without evidence)."""

    errors = {name: validation_scores.get(name) for name in ("arima", "lstm")}
    if any(value is None or value <= 0 for value in errors.values()):
        return {"arima": 0.5, "lstm": 0.5}
    inverse = {name: 1.0 / value for name, value in errors.items()}
    total = sum(inverse.values())
    return {name: round(value / total, 4) for name, value in inverse.items()}


def _improvement_confidence(
    records: list[_Record],
    baseline: dict[tuple[str, int], np.ndarray],
    *,
    resamples: int = 2000,
) -> float:
    """Share of bootstrap samples in which the model beats the last price.

    With ten or more products whole products are resampled (their windows move
    together), otherwise single windows. Errors are scaled by price.
    """

    if not records:
        return 0.0
    gains: dict[object, float] = {}
    clustered = len({record.key for record in records}) >= 10
    for record in records:
        last = baseline[(record.key, record.origin)][: len(record.actual)]
        gain = float(np.mean((np.abs(record.actual - last) - np.abs(record.actual - record.predicted)) / record.actual))
        unit = record.key if clustered else (record.key, record.origin)
        gains[unit] = gains.get(unit, 0.0) + gain
    values = np.array(list(gains.values()))
    if not np.any(values):
        return 0.0
    picks = np.random.default_rng(0).integers(0, len(values), (resamples, len(values)))
    return float(np.mean(values[picks].sum(axis=1) > 0))


def _select(validation_scores: dict[str, float | None], certainty: dict[str, float]) -> tuple[str, str]:
    candidates = {
        name: value
        for name, value in validation_scores.items()
        if name != BASELINE and value is not None
    }
    if not candidates:
        return BASELINE, "No other model could be evaluated, so the last price is used."
    eligible = {
        name: value
        for name, value in candidates.items()
        if value < REQUIRED_IMPROVEMENT and certainty.get(name, 0.0) >= REQUIRED_CERTAINTY
    }
    if not eligible:
        best = min(candidates, key=candidates.get)
        return BASELINE, (
            "No model was reliably more accurate than 'the price stays the same' on past data "
            f"(closest: {MODEL_LABELS[best]}, {candidates[best]:.2f}x the error), so the last price is shown."
        )
    best = min(eligible, key=eligible.get)
    return best, (
        f"{MODEL_LABELS[best]} had the lowest error on past data "
        f"({eligible[best]:.2f}x the error of 'the price stays the same')."
    )


def _error_bands(records: list[_Record], steps: int) -> list[tuple[float, float]] | None:
    """80% band for each forecast step from log errors, pooled by week ahead."""

    errors: list[tuple[int, float]] = [
        (step, float(np.log(actual / predicted)))
        for record in records
        for step, (actual, predicted) in enumerate(zip(record.actual, record.predicted))
    ]
    if len(errors) < 8:
        return None
    pooled = [value for _, value in errors]
    bands = []
    for step in range(steps):
        week = min(step // 7, 3)
        values = [value for s, value in errors if min(s // 7, 3) == week]
        if len(values) < 8:
            values = pooled
        bands.append((float(np.quantile(values, 0.1)), float(np.quantile(values, 0.9))))
    return bands


def forecast_batch(
    series: dict[str, DailySeries],
    *,
    horizon: int,
    lstm=None,
    start_dates: dict[str, date] | None = None,
) -> BatchForecast:
    """Backtest every series, pick one model for the batch and forecast each series.

    ``start_dates`` gives the first date to forecast per series (default: the day
    after its last price). Days between the last price and that date are
    forecast and then discarded, so every value stays attached to its real date.
    """

    if horizon < 1:
        raise ValueError("horizon must be positive")
    usable: dict[str, tuple[DailySeries, int, list[int], list[int]]] = {}
    skipped: dict[str, str] = {}
    for key, item in series.items():
        window = backtest_horizon(len(item), horizon)
        validation, test = backtest_origins(len(item), window)
        if not validation:
            skipped[key] = f"{len(item)} days of history; at least {minimum_days(horizon)} are needed."
            continue
        usable[key] = (item, window, validation, test)
    if not usable:
        raise InsufficientHistory(
            f"At least {minimum_days(horizon)} days of price history are needed to test a forecast."
        )

    records: list[_Record] = []
    for key, (item, window, validation, test) in usable.items():
        spec = select_arima_spec(item.values[: validation[0]])
        origins = validation + test
        histories = [item.values[:origin] for origin in origins]
        predictions = _model_predictions(histories, window, [spec] * len(origins), lstm)
        for index, origin in enumerate(origins):
            actual = item.values[origin : origin + window]
            split = "validation" if origin in validation else "test"
            for name, values in predictions.items():
                records.append(_Record(key, split, origin, name, actual, values[index][: len(actual)]))

    baseline = {(r.key, r.origin): r.predicted for r in records if r.model == BASELINE}
    models = list(dict.fromkeys(r.model for r in records))
    grouped: dict[tuple[str, str], list[_Record]] = {}
    for record in records:
        grouped.setdefault((record.split, record.model), []).append(record)

    def scores(split: str, model: str, key: str | None = None):
        chosen = [r for r in grouped.get((split, model), []) if key is None or r.key == key]
        return _score(chosen, baseline) if chosen else None

    validation_scores = {m: (scores("validation", m) or {}).get("relative_mae") for m in models}
    weights: dict[str, float] = {}
    if "lstm" in models:
        weights = _ensemble_weights(validation_scores)
        by_origin = {(r.key, r.origin, r.model): r for r in records if r.model in ("arima", "lstm")}
        for key, origin in list(baseline):
            arima_record = by_origin[(key, origin, "arima")]
            combined = (
                weights["arima"] * arima_record.predicted
                + weights["lstm"] * by_origin[(key, origin, "lstm")].predicted
            )
            record = _Record(key, arima_record.split, origin, ENSEMBLE, arima_record.actual, combined)
            grouped.setdefault((record.split, ENSEMBLE), []).append(record)
        models.append(ENSEMBLE)
        validation_scores[ENSEMBLE] = (scores("validation", ENSEMBLE) or {}).get("relative_mae")

    certainty = {
        m: _improvement_confidence(grouped.get(("validation", m), []), baseline)
        for m in models
        if m != BASELINE
    }
    selected, reason = _select(validation_scores, certainty)
    pooled_bands = _error_bands(grouped.get(("validation", selected), []), MAX_BACKTEST_HORIZON)

    keys = list(usable)
    starts: dict[str, date] = {}
    lead: dict[str, int] = {}
    for key in keys:
        item = usable[key][0]
        first = (start_dates or {}).get(key) or item.end_date + timedelta(days=1)
        starts[key] = max(first, item.end_date + timedelta(days=1))
        lead[key] = (starts[key] - item.end_date).days - 1
    longest = horizon + max(lead.values())
    final_specs = [select_arima_spec(usable[key][0].values) for key in keys]
    histories = [usable[key][0].values for key in keys]
    final = _model_predictions(histories, longest, final_specs, lstm)
    if weights:
        final[ENSEMBLE] = [
            weights["arima"] * a + weights["lstm"] * b for a, b in zip(final["arima"], final["lstm"])
        ]

    results: dict[str, SeriesForecast] = {}
    inside_total = points_total = 0
    for index, key in enumerate(keys):
        item, window, validation, test = usable[key]
        span = slice(lead[key], lead[key] + horizon)
        predictions = [float(v) for v in final[selected][index][span]]

        own = [r for r in grouped.get(("validation", selected), []) if r.key == key]
        bands = _error_bands(own, horizon)
        if bands is None and pooled_bands is not None:
            bands = [pooled_bands[min(step, len(pooled_bands) - 1)] for step in range(horizon)]
        lower = upper = None
        coverage = None
        if bands is not None:
            lower = [float(min(p, p * np.exp(bands[i][0]))) for i, p in enumerate(predictions)]
            upper = [float(max(p, p * np.exp(bands[i][1]))) for i, p in enumerate(predictions)]
            inside = total = 0
            for record in (r for r in grouped.get(("test", selected), []) if r.key == key):
                for step, (actual, predicted) in enumerate(zip(record.actual, record.predicted)):
                    low, high = bands[min(step, len(bands) - 1)]
                    inside += int(
                        min(predicted, predicted * np.exp(low)) - 1e-9
                        <= actual
                        <= max(predicted, predicted * np.exp(high)) + 1e-9
                    )
                    total += 1
            if total:
                coverage = metrics.rounded(inside / total, 4)
                inside_total += inside
                points_total += total

        spec = final_specs[index]
        label = MODEL_LABELS[selected]
        order: tuple[int, int, int] | None = None
        if selected in ("arima", ENSEMBLE) and spec is not None:
            order = spec.order
            label = spec.label + (" + LSTM" if selected == ENSEMBLE else "")
        elif selected in (BASELINE, "arima"):
            order = (0, 1, 0)  # a random walk is ARIMA(0, 1, 0)

        test_metrics = {m: scores("test", m, key) for m in models}
        results[key] = SeriesForecast(
            key=key,
            selected_model=selected,
            model_label=label,
            arima_order=order,
            is_baseline=selected == BASELINE,
            dates=[starts[key] + timedelta(days=i) for i in range(horizon)],
            predictions=predictions,
            lower=lower,
            upper=upper,
            alternatives={m: [float(v) for v in final[m][index][span]] for m in models},
            test_metrics={m: value for m, value in test_metrics.items() if value},
            backtest_horizon=window,
            validation_origins=len(validation),
            test_origins=len(test),
            test_days=len({day for origin in test for day in range(origin, origin + window)}),
            price_changes=int(np.count_nonzero(np.diff(item.values))),
            interval_coverage=coverage,
        )

    pooled_test = {m: scores("test", m) for m in models}
    return BatchForecast(
        selected_model=selected,
        selection_reason=reason,
        validation_relative_mae=validation_scores,
        pooled_test={m: value for m, value in pooled_test.items() if value},
        ensemble_weights=weights,
        interval_coverage=metrics.rounded(inside_total / points_total, 4) if points_total else None,
        lstm_used=lstm is not None,
        series=results,
        skipped=skipped,
    )
