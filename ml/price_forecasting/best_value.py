"""Transparent best-value score for one product.

Each factor is scaled to the range 0 to 1 before weighting. A higher factor
means the current price looks like better value on that factor. Weights are
configurable. Factors that have no data are dropped and the remaining weights
are scaled so they sum to 1.

Competitor prices are used only when the caller supplies them. This module
does not look up or invent another shop's price.
"""

from __future__ import annotations

from typing import Mapping, Sequence

from price_forecasting.trend import classify_price_trend

DEFAULT_WEIGHTS: dict[str, float] = {
    "price_versus_history": 0.35,
    "distribution_rank": 0.25,
    "forecast_versus_current": 0.25,
    "trend": 0.15,
}
DEFAULT_COMPETITOR_WEIGHT = 0.20
FORECAST_SCALE_PERCENT = 20.0

FACTOR_DEFINITIONS: dict[str, str] = {
    "price_versus_history": (
        "(historical maximum - current price) / (historical maximum - historical minimum). "
        "The score is 1 at the minimum and 0 at the maximum. A constant history scores 0.5."
    ),
    "distribution_rank": (
        "(count of historical prices above the current price + half the count of equal prices) "
        "/ number of historical prices."
    ),
    "forecast_versus_current": (
        "The percent gap from the current price to the last forecast price is clipped to "
        f"±{FORECAST_SCALE_PERCENT:.0f}% and mapped to 0–1. A higher forecast makes the current "
        "price the better value. A lower forecast lowers the score."
    ),
    "trend": "Increasing scores 1, stable scores 0.5, and decreasing scores 0.",
    "competitor_position": (
        "(highest compared price - current price) / (highest compared price - lowest compared price), "
        "using the current price and the supplied competitor prices only."
    ),
}


def score_best_value(
    current_price: float,
    historical_prices: Sequence[float],
    forecast_prices: Sequence[float | Mapping[str, object]] | None = None,
    *,
    trend: str | None = None,
    competitor_prices: Sequence[float] | None = None,
    weights: Mapping[str, float] | None = None,
    stability_threshold_percent: float = 2.0,
    currency: str | None = None,
) -> dict[str, object]:
    """Score the current price. Omit competitors when none were supplied."""

    current = _positive_price(current_price, "current_price")
    history = [_positive_price(price, "historical price") for price in historical_prices]
    if not history:
        raise ValueError("Best-value scoring needs at least one historical price.")

    factors: dict[str, float] = {
        "price_versus_history": _history_position(current, history),
        "distribution_rank": _distribution_rank(current, history),
    }
    limitations: list[str] = []
    derived_trend = trend

    if forecast_prices:
        forecast_result = classify_price_trend(
            current,
            forecast_prices,
            stability_threshold_percent=stability_threshold_percent,
            currency=currency,
        )
        factors["forecast_versus_current"] = _forecast_factor(
            float(forecast_result["percent_change"])
        )
        if derived_trend is None:
            derived_trend = str(forecast_result["trend"])
        elif derived_trend != forecast_result["trend"]:
            limitations.append(
                "The supplied trend label differs from the forecast comparison. "
                "The supplied label was used for the trend factor."
            )
        forecast_summary = {
            "expected_price": forecast_result["expected_price"],
            "percent_change": forecast_result["percent_change"],
            "trend": forecast_result["trend"],
        }
    else:
        forecast_summary = None
        limitations.append(
            "No forecast was supplied. The forecast and trend factors were left out, "
            "and the remaining weights were rescaled to sum to 1."
        )

    if derived_trend is not None:
        factors["trend"] = _trend_factor(derived_trend)

    requested = dict(DEFAULT_WEIGHTS if weights is None else weights)
    _validate_weight_keys(requested)
    competitor_values = _competitor_values(competitor_prices)
    if competitor_values is None:
        limitations.append(
            "No comparable competitor price was supplied. The score does not assume "
            "a price from any other shop."
        )
    else:
        factors["competitor_position"] = _competitor_position(current, competitor_values)
        if "competitor_position" not in requested:
            requested["competitor_position"] = DEFAULT_COMPETITOR_WEIGHT

    available = [name for name in requested if name in factors and requested[name] > 0]
    omitted = [name for name in requested if name not in available]
    if not available:
        raise ValueError("At least one factor with a positive weight is required.")
    applied = _rescale(requested, available)
    score = 100 * sum(applied[name] * factors[name] for name in available)

    return {
        "currency": currency,
        "current_price": current,
        "historical_count": len(history),
        "historical_minimum": min(history),
        "historical_maximum": max(history),
        "best_value_score": score,
        "score_scale": "0 to 100. A higher score means better value on the included factors.",
        "score_basis": _score_basis(forecast_summary is not None, competitor_values is not None),
        "factors": {name: factors[name] for name in available},
        "factor_definitions": {name: FACTOR_DEFINITIONS[name] for name in available},
        "requested_weights": requested,
        "applied_weights": applied,
        "omitted_factors": omitted,
        "contributions": {
            name: 100 * applied[name] * factors[name]
            for name in available
        },
        "forecast": forecast_summary,
        "trend": derived_trend,
        "competitor_prices": competitor_values,
        "competitor_count": 0 if competitor_values is None else len(competitor_values),
        "limitations": limitations,
    }


def _history_position(current: float, history: Sequence[float]) -> float:
    low = min(history)
    high = max(history)
    if high == low:
        return 0.5
    raw = (high - current) / (high - low)
    return min(1.0, max(0.0, raw))


def _distribution_rank(current: float, history: Sequence[float]) -> float:
    above = sum(1 for price in history if price > current)
    equal = sum(1 for price in history if price == current)
    return (above + 0.5 * equal) / len(history)


def _forecast_factor(percent_change: float) -> float:
    clipped = min(1.0, max(-1.0, percent_change / FORECAST_SCALE_PERCENT))
    return 0.5 + 0.5 * clipped


def _trend_factor(label: str) -> float:
    if label == "increasing":
        return 1.0
    if label == "decreasing":
        return 0.0
    if label == "stable":
        return 0.5
    raise ValueError("trend must be increasing, decreasing, or stable.")


def _competitor_position(current: float, competitor_prices: Sequence[float]) -> float:
    pool = [current, *competitor_prices]
    low = min(pool)
    high = max(pool)
    if high == low:
        return 0.5
    return (high - current) / (high - low)


def _competitor_values(competitor_prices: Sequence[float] | None) -> list[float] | None:
    if competitor_prices is None:
        return None
    values = [_positive_price(price, "competitor price") for price in competitor_prices]
    if not values:
        return None
    return values


def _validate_weight_keys(weights: Mapping[str, float]) -> None:
    unknown = set(weights) - set(FACTOR_DEFINITIONS)
    if unknown:
        raise ValueError(f"Unknown best-value weight: {sorted(unknown)}.")
    for name, weight in weights.items():
        if float(weight) < 0:
            raise ValueError(f"Weight for {name} cannot be negative.")


def _rescale(weights: Mapping[str, float], names: Sequence[str]) -> dict[str, float]:
    selected = {name: float(weights[name]) for name in names}
    total = sum(selected.values())
    if total <= 0:
        raise ValueError("At least one factor with a positive weight is required.")
    return {name: value / total for name, value in selected.items()}


def _score_basis(has_forecast: bool, has_competitors: bool) -> str:
    if has_forecast and has_competitors:
        return "history_forecast_and_competitors"
    if has_forecast:
        return "historical_and_forecast"
    if has_competitors:
        return "historical_and_competitors"
    return "historical_only"


def _positive_price(value: object, name: str) -> float:
    try:
        price = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} must be a positive number.") from error
    if price <= 0:
        raise ValueError(f"{name} must be a positive number.")
    return price
