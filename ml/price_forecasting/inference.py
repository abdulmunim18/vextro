"""Inference service for the saved ARIMA price model.

The service loads the model selected in the ARIMA notebook and applies that
fixed order to a new observed-price history. It does not search for a new
order and it does not fill missing dates.

Calling the saved results object directly would continue the Tesco training
series. A request therefore refits the saved order on the observations in
that request. For the saved order, ARIMA(0, 1, 0) with no constant, every
forecast step is the last observed price.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from math import isfinite
from pathlib import Path
from typing import Mapping, Sequence

from price_forecasting.anomaly import detect_price_anomalies
from price_forecasting.trend import classify_price_trend
from shared.model_cache import cached, file_stamp

try:
    from statsmodels.tsa.arima.model import ARIMA, ARIMAResults
except ImportError:  # The closed form below covers the saved order.
    ARIMA = None
    ARIMAResults = None

ML_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ARTIFACT_DIR = ML_ROOT / "artifacts" / "price_arima"
MIN_INFERENCE_OBSERVATIONS = 40
MAX_HORIZON_DAYS = 90
MONEY = Decimal("0.01")
CONFIDENCE_PLACES = Decimal("0.0001")
PERCENT_PLACES = Decimal("0.0001")

CONFIDENCE_CALCULATION = (
    "confidence = round(clip(1 - holdout_sMAPE / 100, 0, 1), 4). "
    "holdout_sMAPE is the symmetric mean absolute percentage error of "
    "model_version price-arima-v1 on its chronological test, stored in "
    "evaluation.json. The value is a property of that saved evaluation. "
    "It is not sampled, not a probability, and not recalculated from the request."
)


class PriceForecastInferenceError(ValueError):
    """The request cannot be forecast with the saved model."""


def infer_price_forecast(
    product_id: int,
    observations: Sequence[Mapping[str, object] | object],
    *,
    currency: str,
    horizon_days: int = 14,
    artifact_dir: Path | None = None,
) -> dict[str, object]:
    """Return the decision contract for one supplied price history."""

    if product_id < 1:
        raise PriceForecastInferenceError("product_id must be a positive integer.")
    normalized_currency = _currency(currency)
    if horizon_days < 1 or horizon_days > MAX_HORIZON_DAYS:
        raise PriceForecastInferenceError(
            f"horizon_days must be from 1 to {MAX_HORIZON_DAYS}."
        )

    model = load_price_model(artifact_dir)
    prepared = preprocess_observations(observations)
    prices = [row["price"] for row in prepared]
    current_price = prices[-1]
    predicted = forecast_saved_order(
        prices,
        model["order"],
        horizon_days,
        trend=str(model["trend"]),
    )
    trend = classify_price_trend(
        current_price,
        predicted,
        stability_threshold_percent=2.0,
        forecast_name=str(model["model_name"]),
        currency=normalized_currency,
    )
    anomaly_report = detect_price_anomalies(
        [{"date": row["date"], "price": row["price"]} for row in prepared]
    )
    last_date = prepared[-1]["date"]
    forecast_points = [
        {
            "forecast_date": last_date + timedelta(days=step),
            "predicted_price": _money(price),
        }
        for step, price in enumerate(predicted, start=1)
    ]
    limitations = _limitations(
        model,
        normalized_currency,
        int(anomaly_report["summary"]["anomaly_count"]),
    )
    return {
        "product_id": product_id,
        "current_price": _money(current_price),
        "forecast_price": _money(predicted[-1]),
        "trend": trend["trend"],
        "confidence": float(model["confidence"]),
        "model_version": model["model_version"],
        "model_name": model["model_name"],
        "currency": normalized_currency,
        "as_of_date": last_date,
        "horizon_days": horizon_days,
        "percent_change": _places(Decimal(str(trend["percent_change"]))),
        "stability_threshold_percent": Decimal("2.00"),
        "confidence_label": model["confidence_label"],
        "confidence_calculation": CONFIDENCE_CALCULATION,
        "holdout_smape": model["holdout_smape"],
        "holdout_points": model["holdout_points"],
        "model_order": list(model["order"]),
        "model_source": model["model_source"],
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
        "limitations": limitations,
        "forecast": forecast_points,
    }


def load_price_model(artifact_dir: Path | None = None) -> dict[str, object]:
    """Load the saved order, trend, and the hold-out score used as confidence."""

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
        "confidence_label": _confidence_label(confidence, holdout_points),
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
            f"Received {len(prepared)}. The ARIMA rolling-origin check used the same minimum."
        )
    return prepared


def forecast_saved_order(
    prices: Sequence[float],
    order: tuple[int, int, int],
    horizon: int,
    *,
    trend: str,
) -> list[float]:
    """Forecast by refitting the saved order on the request history."""

    if order == (0, 1, 0) and trend == "n":
        # A no-constant random walk forecasts the last observation. Fitting it
        # again through maximum likelihood is the same forecast and fails on a
        # flat history because the innovation variance is zero.
        return [float(prices[-1])] * horizon
    if ARIMA is None:
        raise PriceForecastInferenceError(
            "statsmodels is required to forecast an order other than ARIMA(0, 1, 0)."
        )

    fitted = ARIMA(list(prices), order=order, trend=trend).fit()
    predicted = [float(value) for value in fitted.forecast(horizon)]
    if len(predicted) != horizon or any(value <= 0 or not isfinite(value) for value in predicted):
        raise PriceForecastInferenceError("The model did not return a positive forecast.")
    return predicted


def _confidence_from_smape(smape: Decimal) -> Decimal:
    if smape < 0:
        raise PriceForecastInferenceError("The stored sMAPE cannot be negative.")
    score = Decimal("1") - (smape / Decimal("100"))
    if score < 0:
        score = Decimal("0")
    if score > 1:
        score = Decimal("1")
    return score.quantize(CONFIDENCE_PLACES, rounding=ROUND_HALF_UP)


def _confidence_label(score: Decimal, holdout_points: int) -> str:
    """Map the numeric score to the label stored by the existing forecast table.

    The table accepts only low, medium, or high. A hold-out shorter than the
    40-observation inference minimum stays low: the numeric score can look
    strong while the test is too short to support a stronger label.
    """

    if holdout_points < MIN_INFERENCE_OBSERVATIONS or score < Decimal("0.60"):
        return "low"
    if score < Decimal("0.80"):
        return "medium"
    return "high"


def _limitations(model: Mapping[str, object], currency: str, anomaly_count: int) -> list[str]:
    limitations = [
        (
            "product_id is copied from the request. This call does not check "
            "that the id exists in the VEXTRO database."
        ),
        (
            "ARIMA(0, 1, 0) with no constant forecasts the last observed price "
            "at every horizon step. The expected move is stable when that price "
            "is compared with itself."
        ),
        (
            f"Confidence {model['confidence']} comes from hold-out sMAPE "
            f"{model['holdout_smape']} on {model['holdout_points']} chronological "
            f"test days for {model['model_version']}. The database label is "
            f"{model['confidence_label']} because that test is shorter than "
            f"{MIN_INFERENCE_OBSERVATIONS} observations."
        ),
        (
            "The hold-out was Tesco Nescafe Original Instant Coffee 300g in GBP. "
            "It is not a Daraz or PriceOye result, and on that test ARIMA matched "
            "the naive last-price forecast."
        ),
        (
            f"{anomaly_count} unusual moves were found in the supplied history. "
            "A large decrease is a sudden-discount candidate, not a data error."
        ),
        "Forecast dates are the next calendar days after the last observation. The model forecasts future observed steps.",
    ]
    if currency != model["evaluation_currency"]:
        limitations.append(
            f"The request currency is {currency}. The saved confidence was measured in "
            f"{model['evaluation_currency']}."
        )
    return limitations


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
