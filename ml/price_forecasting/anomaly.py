"""Causal modified z-score detector for unusual shelf-price changes.

A rolling z-score on the price level does not fit a shelf series that sits
still for many days: the standard deviation inside those stretches is zero.
An interquartile-range fence has the same problem. A zero interquartile
range would call every later non-zero change an outlier, including a move
of one penny.

This detector scores the percent change from the previous observed price.
The reference window contains earlier changes only, so the point being
judged is not part of its own threshold. The score is the modified z-score
of Iglewicz and Hoaglin. When the recent changes are flat, the median
absolute deviation is zero and the z-score is undefined; the move is then
judged against an absolute percent floor.

A large fall is reported as a sudden-discount candidate. It is not reported
as a damaged row. Missing prices stay missing.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from math import isfinite
from statistics import median
from typing import Mapping, Sequence

MODIFIED_Z_SCALE = 0.6745


@dataclass(frozen=True)
class AnomalyConfig:
    """Thresholds for the causal percent-change detector."""

    window: int = 14
    minimum_history: int = 7
    z_threshold: float = 3.5
    minimum_percent_change: float = 5.0
    flat_history_percent: float = 10.0
    reversal_steps: int = 7

    def validate(self) -> None:
        if self.window < 1:
            raise ValueError("window must be at least 1.")
        if self.minimum_history < 1:
            raise ValueError("minimum_history must be at least 1.")
        if self.z_threshold <= 0:
            raise ValueError("z_threshold must be positive.")
        if self.minimum_percent_change < 0:
            raise ValueError("minimum_percent_change cannot be negative.")
        if self.flat_history_percent < self.minimum_percent_change:
            raise ValueError(
                "flat_history_percent must be at least minimum_percent_change."
            )
        if self.reversal_steps < 1:
            raise ValueError("reversal_steps must be at least 1.")


def detect_price_anomalies(
    observations: Sequence[Mapping[str, object] | tuple[object, object]],
    config: AnomalyConfig | None = None,
) -> dict[str, object]:
    """Score each date. Missing prices are retained and are not anomalies."""

    settings = config or AnomalyConfig()
    settings.validate()
    rows = _prepare_rows(observations)
    points = [_point_shell(row) for row in rows]
    changes: list[float] = []
    observed_positions: list[int] = []
    previous_observed: dict[str, object] | None = None

    for index, point in enumerate(points):
        if point["price"] is None:
            continue
        observed_positions.append(index)
        point["observed_index"] = len(observed_positions) - 1
        if previous_observed is None:
            point["direction"] = "unscored"
            point["labels"] = ["series_start"]
            point["reason"] = "First observed price. No earlier price is available to score a change."
            previous_observed = point
            continue

        percent_change = _percent_change(
            float(previous_observed["price"]),
            float(point["price"]),
        )
        point["previous_observed_date"] = previous_observed["date"]
        point["previous_observed_price"] = previous_observed["price"]
        point["days_since_previous_observation"] = (
            _as_date(point["date"]) - _as_date(previous_observed["date"])
        ).days
        point["percent_change"] = percent_change
        _score_change(point, changes, settings)
        changes.append(percent_change)
        previous_observed = point

    _mark_fluctuations(points, observed_positions, settings.reversal_steps)
    for point in points:
        point.pop("observed_index", None)

    return {
        "method": "causal_modified_zscore_on_percent_changes",
        "method_note": (
            "The score uses the percent change from the previous observed price. "
            "A rolling z-score or interquartile fence on the price level is not used, "
            "because long constant stretches have a scale of zero and would either "
            "score nothing or flag every penny. The reference window excludes the "
            "change being judged. A large decrease is a sudden-discount candidate, "
            "not an automatic data error. Missing prices are left blank."
        ),
        "config": {
            "window": settings.window,
            "minimum_history": settings.minimum_history,
            "z_threshold": settings.z_threshold,
            "minimum_percent_change": settings.minimum_percent_change,
            "flat_history_percent": settings.flat_history_percent,
            "reversal_steps": settings.reversal_steps,
            "modified_z_scale": MODIFIED_Z_SCALE,
        },
        "summary": _summarize(points),
        "anomalies": [point for point in points if point["is_anomaly"]],
        "points": points,
    }


def _score_change(
    point: dict[str, object],
    prior_changes: Sequence[float],
    settings: AnomalyConfig,
) -> None:
    percent_change = float(point["percent_change"])
    if percent_change > 0:
        point["direction"] = "increase"
    elif percent_change < 0:
        point["direction"] = "decrease"
    else:
        point["direction"] = "unchanged"
        point["reason"] = "The price is the same as the previous observed price."
        return

    reference = list(prior_changes[-settings.window:])
    point["reference_change_count"] = len(reference)
    if len(reference) < settings.minimum_history:
        point["direction"] = "unscored"
        point["reason"] = (
            f"Only {len(reference)} earlier changes are available. "
            f"Scoring starts after {settings.minimum_history} changes."
        )
        return

    center = median(reference)
    mad = median([abs(value - center) for value in reference])
    point["reference_median_change"] = center
    point["reference_mad"] = mad
    absolute_change = abs(percent_change)

    if mad == 0:
        point["scale"] = "flat_recent_changes"
        point["modified_z"] = None
        if absolute_change >= settings.flat_history_percent:
            _mark_anomaly(point, percent_change)
            point["reason"] = (
                f"The price changed {percent_change:.4f}% from the previous observed price. "
                "The median absolute deviation of the recent changes is 0, so the modified "
                f"z-score is undefined. The move meets the {settings.flat_history_percent:.1f}% "
                "floor used for a flat recent window."
            )
        else:
            point["reason"] = (
                f"The price changed {percent_change:.4f}%. Recent changes are flat, and this "
                f"move is below the {settings.flat_history_percent:.1f}% floor."
            )
        return

    modified_z = MODIFIED_Z_SCALE * (percent_change - center) / mad
    point["scale"] = "modified_z"
    point["modified_z"] = modified_z
    if abs(modified_z) >= settings.z_threshold and absolute_change >= settings.minimum_percent_change:
        _mark_anomaly(point, percent_change)
        point["reason"] = (
            f"The modified z-score is {modified_z:.4f}, beyond ±{settings.z_threshold}. "
            f"The price changed {percent_change:.4f}%, which also clears the "
            f"{settings.minimum_percent_change:.1f}% minimum. The reference window "
            "contains earlier changes only."
        )
        return

    if absolute_change < settings.minimum_percent_change:
        point["reason"] = (
            f"The price changed {percent_change:.4f}%, below the "
            f"{settings.minimum_percent_change:.1f}% minimum, so it is not an anomaly."
        )
        return

    point["reason"] = (
        f"The price changed {percent_change:.4f}%. The modified z-score is {modified_z:.4f}, "
        f"inside ±{settings.z_threshold}, so the move is consistent with recent changes."
    )


def _mark_anomaly(point: dict[str, object], percent_change: float) -> None:
    point["is_anomaly"] = True
    if percent_change > 0:
        point["labels"] = ["unusual_increase"]
        return
    point["labels"] = ["unusual_decrease", "sudden_discount_candidate"]


def _mark_fluctuations(
    points: Sequence[dict[str, object]],
    observed_positions: Sequence[int],
    reversal_steps: int,
) -> None:
    anomaly_positions = [
        position
        for position in observed_positions
        if points[position]["is_anomaly"]
    ]
    for left, right in zip(anomaly_positions, anomaly_positions[1:]):
        left_point = points[left]
        right_point = points[right]
        left_direction = left_point["direction"]
        right_direction = right_point["direction"]
        opposite = {left_direction, right_direction} == {"increase", "decrease"}
        steps_between = int(right_point["observed_index"]) - int(left_point["observed_index"]) - 1
        if not opposite or steps_between > reversal_steps:
            continue
        note = (
            " It is also an unexpected fluctuation: an unusual move in the opposite "
            f"direction occurs within {reversal_steps} observed steps."
        )
        for point in (left_point, right_point):
            labels = list(point["labels"])
            if "unexpected_fluctuation" in labels:
                continue
            labels.append("unexpected_fluctuation")
            point["labels"] = labels
            point["reason"] = str(point["reason"]) + note


def _summarize(points: Sequence[dict[str, object]]) -> dict[str, object]:
    observed_prices = [float(point["price"]) for point in points if point["price"] is not None]
    anomalies = [point for point in points if point["is_anomaly"]]
    unflagged_changes = [
        abs(float(point["percent_change"]))
        for point in points
        if point["percent_change"] is not None and not point["is_anomaly"]
    ]
    return {
        "row_count": len(points),
        "observed_count": len(observed_prices),
        "missing_count": sum(1 for point in points if point["direction"] == "missing"),
        "anomaly_count": len(anomalies),
        "unusual_increase_count": sum(
            1 for point in anomalies if "unusual_increase" in point["labels"]
        ),
        "unusual_decrease_count": sum(
            1 for point in anomalies if "unusual_decrease" in point["labels"]
        ),
        "sudden_discount_candidate_count": sum(
            1 for point in anomalies if "sudden_discount_candidate" in point["labels"]
        ),
        "unexpected_fluctuation_count": sum(
            1 for point in anomalies if "unexpected_fluctuation" in point["labels"]
        ),
        "treated_as_data_error_count": sum(
            1 for point in points if point["treated_as_data_error"]
        ),
        "historical_minimum": min(observed_prices) if observed_prices else None,
        "historical_maximum": max(observed_prices) if observed_prices else None,
        "largest_abs_percent_change_not_flagged": (
            max(unflagged_changes) if unflagged_changes else None
        ),
    }


def _point_shell(row: tuple[date, float | None]) -> dict[str, object]:
    observed_date, price = row
    if price is None:
        return {
            "date": observed_date.isoformat(),
            "price": None,
            "previous_observed_date": None,
            "previous_observed_price": None,
            "days_since_previous_observation": None,
            "percent_change": None,
            "reference_change_count": None,
            "reference_median_change": None,
            "reference_mad": None,
            "modified_z": None,
            "scale": None,
            "is_anomaly": False,
            "direction": "missing",
            "labels": ["missing_price"],
            "treated_as_data_error": False,
            "reason": (
                "No price was captured. The day was left blank. It is not an anomaly "
                "and it was not filled with an earlier price."
            ),
        }
    return {
        "date": observed_date.isoformat(),
        "price": price,
        "previous_observed_date": None,
        "previous_observed_price": None,
        "days_since_previous_observation": None,
        "percent_change": None,
        "reference_change_count": None,
        "reference_median_change": None,
        "reference_mad": None,
        "modified_z": None,
        "scale": None,
        "is_anomaly": False,
        "direction": "unscored",
        "labels": [],
        "treated_as_data_error": False,
        "reason": "",
    }


def _prepare_rows(
    observations: Sequence[Mapping[str, object] | tuple[object, object]],
) -> list[tuple[date, float | None]]:
    rows: list[tuple[date, float | None]] = []
    for item in observations:
        raw_date, raw_price = _read_item(item)
        rows.append((_as_date(raw_date), _as_price(raw_price)))
    rows.sort(key=lambda row: row[0])
    seen: set[date] = set()
    for observed_date, _price in rows:
        if observed_date in seen:
            raise ValueError(f"Duplicate observation date: {observed_date.isoformat()}.")
        seen.add(observed_date)
    return rows


def _read_item(
    item: Mapping[str, object] | tuple[object, object],
) -> tuple[object, object]:
    if isinstance(item, Mapping):
        if "date" not in item:
            raise ValueError("Each observation needs a date.")
        return item["date"], item.get("price")
    if len(item) != 2:
        raise ValueError("Each observation must be a date and a price.")
    return item[0], item[1]


def _as_date(value: object) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value[:10])
    raise ValueError(f"Unusable observation date: {value!r}.")


def _as_price(value: object) -> float | None:
    if value is None:
        return None
    if isinstance(value, str) and value.strip() == "":
        return None
    try:
        if value != value:  # NaN is the only float that is not equal to itself.
            return None
    except TypeError:
        pass
    try:
        price = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"Unusable price: {value!r}.") from error
    if not isfinite(price) or price <= 0:
        raise ValueError(f"Price must be a positive finite number. Received {price}.")
    return price


def _percent_change(previous_price: float, price: float) -> float:
    return (price - previous_price) / previous_price * 100
