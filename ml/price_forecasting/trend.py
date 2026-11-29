"""Classify the expected price path from a forecast and the current price.

The label compares the last forecast price with the price at the forecast
origin. It does not replace the stored-history buy-now rule in the API.
"""

from __future__ import annotations

from typing import Mapping, Sequence

TrendLabel = str

THRESHOLD_REASON = (
    "A forecast that finishes within the threshold of the current price is stable. "
    "The default threshold is 2 percent. That is the same width as the band in the "
    "stored-history buy-now rule, and it is configurable here. This label is a "
    "forecast comparison. It does not replace that buy-now rule."
)


def classify_price_trend(
    current_price: float,
    forecast_prices: Sequence[float | Mapping[str, object]],
    *,
    stability_threshold_percent: float = 2.0,
    forecast_name: str = "forecast",
    currency: str | None = None,
) -> dict[str, object]:
    """Return increasing, decreasing, or stable for the end of the forecast."""

    current = _positive_price(current_price, "current_price")
    if stability_threshold_percent < 0:
        raise ValueError("stability_threshold_percent cannot be negative.")
    values, dates = _forecast_values(forecast_prices)
    if not values:
        raise ValueError("A trend classification needs at least one forecast price.")

    expected = values[-1]
    percent_change = (expected - current) / current * 100
    mean_price = sum(values) / len(values)
    label = _label_for(percent_change, stability_threshold_percent)
    return {
        "forecast_name": forecast_name,
        "currency": currency,
        "current_price": current,
        "expected_price": expected,
        "expected_price_date": dates[-1],
        "forecast_prices": values,
        "forecast_dates": dates,
        "horizon_days": len(values),
        "mean_forecast_price": mean_price,
        "percent_change": percent_change,
        "percent_change_calculation": (
            f"({expected} - {current}) / {current} * 100 = {percent_change}"
        ),
        "stability_threshold_percent": stability_threshold_percent,
        "threshold_reason": THRESHOLD_REASON,
        "trend": label,
        "comparison": (
            "The expected price is the last price in the forecast horizon. "
            "Percentage change is that price minus the current price, divided by the current price."
        ),
    }


def _label_for(percent_change: float, threshold: float) -> TrendLabel:
    if percent_change > threshold:
        return "increasing"
    if percent_change < -threshold:
        return "decreasing"
    if -threshold <= percent_change <= threshold:
        return "stable"
    raise ValueError(f"Percent change {percent_change} could not be classified.")


def _forecast_values(
    forecast_prices: Sequence[float | Mapping[str, object]],
) -> tuple[list[float], list[str | None]]:
    values: list[float] = []
    dates: list[str | None] = []
    for item in forecast_prices:
        if isinstance(item, Mapping):
            if "predicted_price" not in item:
                raise ValueError("A forecast mapping needs predicted_price.")
            values.append(_positive_price(item["predicted_price"], "predicted_price"))
            raw_date = item.get("forecast_date", item.get("date"))
            dates.append(None if raw_date is None else str(raw_date)[:10])
        else:
            values.append(_positive_price(item, "predicted_price"))
            dates.append(None)
    return values, dates


def _positive_price(value: object, name: str) -> float:
    try:
        price = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} must be a positive number.") from error
    if price <= 0:
        raise ValueError(f"{name} must be a positive number.")
    return price
