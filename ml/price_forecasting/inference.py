"""Forecast one supplied price history.

``infer_price_forecast`` backtests every model of ``price_forecasting.engine``
on the supplied history, picks one and forecasts the following days. Errors and
confidence in the response are measured on that same history. Nothing is
written to the database.

``load_price_model`` reads the saved notebook model (price-arima-v1, an
ARIMA(0, 1, 0) fitted on one Tesco series). It is kept for reference and is no
longer used to forecast.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from math import isfinite
from pathlib import Path
from typing import Mapping, Sequence

from price_forecasting import engine
from price_forecasting.anomaly import detect_price_anomalies
from price_forecasting.series import MAX_FILL_DAYS, build_daily_series
from price_forecasting.trend import classify_price_trend
from shared.model_cache import cached, file_stamp

try:
    from statsmodels.tsa.arima.model import ARIMAResults
except ImportError:
    ARIMAResults = None

ML_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ARTIFACT_DIR = ML_ROOT / "artifacts" / "price_arima"
MIN_INFERENCE_OBSERVATIONS = 40
MAX_HORIZON_DAYS = 90
MONEY = Decimal("0.01")
CONFIDENCE_PLACES = Decimal("0.0001")
PERCENT_PLACES = Decimal("0.0001")


class PriceForecastInferenceError(ValueError):
    """The request cannot be forecast."""


def infer_price_forecast(
    product_id: int,
    observations: Sequence[Mapping[str, object] | object],
    *,
    currency: str,
    horizon_days: int = 14,
    lstm_dir: Path | None = None,
) -> dict[str, object]:
    """Return the decision contract for one supplied price history."""

    if product_id < 1:
        raise PriceForecastInferenceError("product_id must be a positive integer.")
    normalized_currency = _currency(currency)
    if horizon_days < 1 or horizon_days > MAX_HORIZON_DAYS:
        raise PriceForecastInferenceError(
            f"horizon_days must be from 1 to {MAX_HORIZON_DAYS}."
        )

    prepared = preprocess_observations(observations)
    rows = [(row["date"], row["price"]) for row in prepared]
    latest = build_daily_series(rows)
    whole = build_daily_series(rows, keep_latest_stretch=False)
    # Short gaps are filled. Older data before a long gap is dropped, unless
    # what remains is too short to test; then every gap is filled and disclosed.
    use_whole = len(latest) < engine.minimum_days(horizon_days)
    series = whole if use_whole else latest
    long_gaps_filled = use_whole and latest.start_date != whole.start_date
    dropped_before = None if use_whole or latest.start_date == whole.start_date else latest.start_date

    lstm = engine.load_lstm(lstm_dir)
    try:
        batch = engine.forecast_batch({"request": series}, horizon=horizon_days, lstm=lstm)
    except engine.InsufficientHistory as error:
        raise PriceForecastInferenceError(str(error)) from error
    item = batch.series["request"]
    chosen = item.test_metrics[item.selected_model]
    naive = item.test_metrics[engine.BASELINE]
    score, label = engine.confidence(item, horizon_days)

    current_price = prepared[-1]["price"]
    trend = classify_price_trend(
        current_price,
        item.predictions,
        stability_threshold_percent=2.0,
        forecast_name=item.model_label,
        currency=normalized_currency,
    )
    anomaly_report = detect_price_anomalies(
        [{"date": row["date"], "price": row["price"]} for row in prepared]
    )

    return {
        "product_id": product_id,
        "current_price": _money(current_price),
        "forecast_price": _money(item.predictions[-1]),
        "trend": trend["trend"],
        "confidence": score,
        "model_version": engine.ENGINE_VERSION,
        "model_name": item.selected_model,
        "model_label": item.model_label,
        "is_baseline": item.is_baseline,
        "selection_reason": batch.selection_reason,
        "currency": normalized_currency,
        "as_of_date": prepared[-1]["date"],
        "horizon_days": horizon_days,
        "percent_change": _places(Decimal(str(trend["percent_change"]))),
        "stability_threshold_percent": Decimal("2.00"),
        "confidence_label": label,
        "confidence_calculation": engine.CONFIDENCE_CALCULATION,
        "holdout_smape": float(chosen["smape"]),
        "holdout_points": int(chosen["points"]),
        "holdout_mae": chosen["mae"],
        "holdout_rmse": chosen["rmse"],
        "holdout_wape": chosen["wape"],
        "holdout_mape": chosen["mape"],
        "holdout_relative_mae": chosen["relative_mae"],
        "model_comparison": item.test_metrics,
        "model_order": list(item.arima_order) if item.arima_order else None,
        "model_source": (
            "chosen and fitted on the request history"
            + (", with the saved global LSTM as one candidate" if batch.lstm_used else "")
        ),
        "anomalies": [
            {
                "observed_date": date.fromisoformat(str(point["date"])),
                "price": _money(point["price"]),
                "percent_change": _places(Decimal(str(point["percent_change"]))),
                "labels": list(point["labels"]),
                "treated_as_data_error": False,
            }
            for point in anomaly_report["anomalies"]
        ],
        "limitations": _limitations(
            batch.selection_reason,
            item,
            chosen,
            naive,
            horizon_days,
            filled_days=series.filled_days,
            long_gaps_filled=long_gaps_filled,
            dropped_before=dropped_before,
            anomaly_count=int(anomaly_report["summary"]["anomaly_count"]),
        ),
        "forecast": [
            {
                "forecast_date": day,
                "predicted_price": _money(price),
                "lower_price": _money(item.lower[index]) if item.lower else None,
                "upper_price": _money(item.upper[index]) if item.upper else None,
            }
            for index, (day, price) in enumerate(zip(item.dates, item.predictions))
        ],
    }


def load_price_model(artifact_dir: Path | None = None) -> dict[str, object]:
    """Load the saved notebook order, trend and hold-out score (reference only)."""

    directory = artifact_dir or DEFAULT_ARTIFACT_DIR
    names = (
        "model_config.json",
        "evaluation.json",
        "preprocessing_config.json",
        "arima_model.pkl",
    )
    stamps = tuple(file_stamp(directory / name) for name in names)
    if any(stamp is None for stamp in stamps):
        loaded = _load_price_model(directory)
    else:
        loaded = cached(("price", stamps), lambda: _load_price_model(directory))
    if not isinstance(loaded, dict):
        raise PriceForecastInferenceError("The saved price model could not be read.")
    return dict(loaded)


def _load_price_model(directory: Path) -> dict[str, object]:
    """Read the price artifact. The public loader keeps the result."""

    config = _read_json(directory / "model_config.json")
    evaluation = _read_json(directory / "evaluation.json")
    preprocessing = _read_json(directory / "preprocessing_config.json")
    order = (
        int(config["order"]["p"]),
        int(config["order"]["d"]),
        int(config["order"]["q"]),
    )
    holdout = evaluation["holdout_test"]["arima"]
    smape = Decimal(str(holdout["smape"]))
    confidence = _confidence_from_smape(smape)
    holdout_points = int(preprocessing["test_rows"])
    source = "model_config.json"
    trend = "n"
    pickle_path = directory / "arima_model.pkl"

    if pickle_path.exists() and ARIMAResults is not None:
        loaded = ARIMAResults.load(pickle_path)
        loaded_order = tuple(loaded.model.order)
        loaded_trend = str(loaded.specification["trend"])
        if loaded_order != order:
            raise PriceForecastInferenceError(
                "The saved pickle order does not match model_config.json."
            )
        if loaded_trend != "n":
            raise PriceForecastInferenceError(
                "The saved model has a constant. This service expects trend 'n'."
            )
        order = loaded_order
        trend = loaded_trend
        source = pickle_path.name
    elif not pickle_path.exists():
        raise PriceForecastInferenceError(f"Saved model was not found at {pickle_path}.")
    elif order != (0, 1, 0):
        raise PriceForecastInferenceError(
            "statsmodels is required to load this model order."
        )

    return {
        "model_name": str(config["model_name"]),
        "model_version": str(config["model_version"]),
        "order": order,
        "trend": trend,
        "confidence": confidence,
        "confidence_label": _saved_confidence_label(confidence, holdout_points),
        "holdout_smape": float(smape),
        "holdout_points": holdout_points,
        "evaluation_currency": str(preprocessing["currency"]),
        "model_source": source,
    }


def preprocess_observations(
    observations: Sequence[Mapping[str, object] | object],
) -> list[dict[str, object]]:
    """Sort observed prices. A blank price is rejected instead of being filled."""

    if not observations:
        raise PriceForecastInferenceError("At least one observed price is required.")

    prepared: list[dict[str, object]] = []
    for item in observations:
        observed_date, raw_price = _read_observation(item)
        parsed_date = _as_date(observed_date)
        if raw_price is None or (isinstance(raw_price, str) and raw_price.strip() == ""):
            raise PriceForecastInferenceError(
                f"Missing price on {parsed_date.isoformat()}. "
                "Omit a day that was not captured. Do not fill it with the previous price."
            )
        try:
            if raw_price != raw_price:
                raise PriceForecastInferenceError(
                    f"Missing price on {parsed_date.isoformat()}."
                )
        except TypeError:
            pass
        try:
            price = float(raw_price)
        except (TypeError, ValueError) as error:
            raise PriceForecastInferenceError(
                f"Unusable price on {parsed_date.isoformat()}."
            ) from error
        if not isfinite(price) or price <= 0:
            raise PriceForecastInferenceError(
                f"Price on {parsed_date.isoformat()} must be a positive finite number."
            )
        prepared.append({"date": parsed_date, "price": price})

    prepared.sort(key=lambda row: row["date"])
    seen: set[date] = set()
    for row in prepared:
        if row["date"] in seen:
            raise PriceForecastInferenceError(
                f"Duplicate observation date: {row['date'].isoformat()}."
            )
        seen.add(row["date"])

    if len(prepared) < MIN_INFERENCE_OBSERVATIONS:
        raise PriceForecastInferenceError(
            f"At least {MIN_INFERENCE_OBSERVATIONS} observed prices are required. "
            f"Received {len(prepared)}."
        )
    return prepared


def _limitations(
    selection_reason: str,
    item: "engine.SeriesForecast",
    chosen: Mapping[str, object],
    naive: Mapping[str, object],
    horizon_days: int,
    *,
    filled_days: int,
    long_gaps_filled: bool,
    dropped_before: date | None,
    anomaly_count: int,
) -> list[str]:
    limitations = [
        (
            "product_id is copied from the request. This call does not check "
            "that the id exists in the VEXTRO database."
        ),
        selection_reason,
        (
            f"Error on {item.test_days} recent days the model did not see "
            f"(windows of {item.backtest_horizon} days): sMAPE {chosen['smape']}%, "
            f"last-price baseline {naive['smape']}%."
        ),
        (
            f"{anomaly_count} unusual moves were found in the supplied history. "
            "A large decrease is a sudden-discount candidate, not a data error."
        ),
        "Forecast dates are the calendar days after the last observation.",
    ]
    if item.is_baseline:
        limitations.append("The forecast repeats the last observed price; it does not predict a change.")
    if item.price_changes == 0:
        limitations.append("The price never changed in this history, so a change cannot be anticipated.")
    if item.backtest_horizon < horizon_days:
        limitations.append(
            f"Accuracy was only measured up to {item.backtest_horizon} days ahead; later days are less certain."
        )
    if filled_days:
        limitations.append(
            f"{filled_days} days without a captured price were filled with the previous price"
            + (f", including gaps longer than {MAX_FILL_DAYS} days." if long_gaps_filled else ".")
        )
    if dropped_before is not None:
        limitations.append(
            f"Only prices from {dropped_before.isoformat()} were used: older ones are separated by a gap "
            f"of more than {MAX_FILL_DAYS} days."
        )
    return limitations


def _confidence_from_smape(smape: Decimal) -> Decimal:
    if smape < 0:
        raise PriceForecastInferenceError("The stored sMAPE cannot be negative.")
    score = Decimal("1") - (smape / Decimal("100"))
    if score < 0:
        score = Decimal("0")
    if score > 1:
        score = Decimal("1")
    return score.quantize(CONFIDENCE_PLACES, rounding=ROUND_HALF_UP)


def _saved_confidence_label(score: Decimal, holdout_points: int) -> str:
    """Label of the saved notebook model (its hold-out is too short to rate above low)."""

    if holdout_points < MIN_INFERENCE_OBSERVATIONS or score < Decimal("0.60"):
        return "low"
    if score < Decimal("0.80"):
        return "medium"
    return "high"


def _read_json(path: Path) -> dict[str, object]:
    if not path.exists():
        raise PriceForecastInferenceError(f"Required model file was not found: {path.name}.")
    return json.loads(path.read_text(encoding="utf-8"))


def _read_observation(item: Mapping[str, object] | object) -> tuple[object, object]:
    if isinstance(item, Mapping):
        observed_date = item.get("observed_date", item.get("date"))
        return observed_date, item.get("price")
    observed_date = getattr(item, "observed_date", getattr(item, "date", None))
    return observed_date, getattr(item, "price", None)


def _as_date(value: object) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value[:10])
    raise PriceForecastInferenceError(f"Unusable observation date: {value!r}.")


def _currency(value: str) -> str:
    normalized = value.strip().upper()
    if len(normalized) != 3 or not normalized.isalpha():
        raise PriceForecastInferenceError("currency must contain exactly three letters.")
    return normalized


def _money(value: object) -> Decimal:
    return Decimal(str(value)).quantize(MONEY, rounding=ROUND_HALF_UP)


def _places(value: Decimal) -> Decimal:
    return value.quantize(PERCENT_PLACES, rounding=ROUND_HALF_UP)
