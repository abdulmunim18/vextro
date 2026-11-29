"""Charts for the price-intelligence sample."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Sequence

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

try:
    plt.style.use("seaborn-v0_8-whitegrid")
except OSError:
    pass


def save_price_intelligence_figures(
    anomaly_report: dict[str, object],
    trend_report: dict[str, object],
    score_report: dict[str, object],
    *,
    history: Sequence[tuple[str, float]],
    held_out: Sequence[tuple[str, float]],
    figure_dir: Path,
) -> dict[str, str]:
    """Write the anomaly, trend, and best-value charts."""

    figure_dir.mkdir(parents=True, exist_ok=True)
    anomaly_path = figure_dir / "tesco_price_anomalies.png"
    trend_path = figure_dir / "tesco_price_trend.png"
    score_path = figure_dir / "tesco_best_value.png"
    _save_anomaly_chart(anomaly_report, anomaly_path)
    _save_trend_chart(trend_report, history, held_out, trend_path)
    _save_score_chart(score_report, score_path)
    return {
        "anomalies": str(anomaly_path),
        "trend": str(trend_path),
        "best_value": str(score_path),
    }


def _save_anomaly_chart(report: dict[str, object], path: Path) -> None:
    points = list(report["points"])
    summary = dict(report["summary"])
    figure, axis = plt.subplots(figsize=(11, 4.8))
    labeled_line = False
    segment_dates: list[datetime] = []
    segment_prices: list[float] = []

    def draw_segment() -> None:
        nonlocal labeled_line
        if not segment_dates:
            return
        axis.plot(
            segment_dates,
            segment_prices,
            color="#111827",
            linewidth=1.6,
            label="Observed price" if not labeled_line else None,
        )
        labeled_line = True
        segment_dates.clear()
        segment_prices.clear()

    for point in points:
        price = point["price"]
        if price is None:
            draw_segment()
            continue
        segment_dates.append(_as_datetime(point["date"]))
        segment_prices.append(float(price))
    draw_segment()

    increases = [point for point in points if "unusual_increase" in point["labels"]]
    decreases = [point for point in points if "unusual_decrease" in point["labels"]]
    if increases:
        axis.scatter(
            [_as_datetime(point["date"]) for point in increases],
            [float(point["price"]) for point in increases],
            color="#9a3412",
            marker="^",
            s=46,
            zorder=3,
            label="Unusual increase",
        )
    if decreases:
        axis.scatter(
            [_as_datetime(point["date"]) for point in decreases],
            [float(point["price"]) for point in decreases],
            color="#1d4ed8",
            marker="v",
            s=46,
            zorder=3,
            label="Unusual decrease",
        )
    if summary["historical_minimum"] is not None:
        axis.axhline(
            float(summary["historical_minimum"]),
            color="#0f6b4c",
            linestyle="--",
            linewidth=1,
            label=f"Observed minimum £{float(summary['historical_minimum']):.2f}",
        )
        axis.axhline(
            float(summary["historical_maximum"]),
            color="#b45309",
            linestyle="--",
            linewidth=1,
            label=f"Observed maximum £{float(summary['historical_maximum']):.2f}",
        )
    axis.set_title("Unusual moves on the Tesco 300g price series")
    axis.set_xlabel("Date")
    axis.set_ylabel("Price (GBP)")
    axis.legend(loc="best")
    figure.autofmt_xdate()
    figure.tight_layout()
    figure.savefig(path, dpi=140)
    plt.close(figure)


def _save_trend_chart(
    trend_report: dict[str, object],
    history: Sequence[tuple[str, float]],
    held_out: Sequence[tuple[str, float]],
    path: Path,
) -> None:
    current = float(trend_report["current_price"])
    threshold = float(trend_report["stability_threshold_percent"])
    lower = current * (1 - threshold / 100)
    upper = current * (1 + threshold / 100)
    figure, axis = plt.subplots(figsize=(11, 4.8))
    axis.plot(
        [_as_datetime(item[0]) for item in history],
        [item[1] for item in history],
        color="#111827",
        linewidth=1.6,
        label="Price used for the forecast",
    )
    axis.axhline(current, color="#1d4ed8", linewidth=1.2, label=f"Current price £{current:.2f}")
    axis.axhline(lower, color="#94a3b8", linestyle=":", linewidth=1, label=f"Stable band ±{threshold:.0f}%")
    axis.axhline(upper, color="#94a3b8", linestyle=":", linewidth=1)
    forecast_dates = trend_report["forecast_dates"]
    forecast_prices = trend_report["forecast_prices"]
    axis.plot(
        [_as_datetime(item) for item in forecast_dates],
        forecast_prices,
        color="#0f6b4c",
        marker="o",
        linewidth=1.6,
        label="ARIMA prediction",
    )
    if held_out:
        axis.plot(
            [_as_datetime(item[0]) for item in held_out],
            [item[1] for item in held_out],
            color="#6b7280",
            linestyle="--",
            marker="o",
            linewidth=1,
            label="Held-out actual",
        )
    training_prices = [item[1] for item in history]
    axis.axhline(
        min(training_prices),
        color="#0f6b4c",
        linestyle="--",
        linewidth=1,
        label=f"Training minimum £{min(training_prices):.2f}",
    )
    axis.axhline(
        max(training_prices),
        color="#b45309",
        linestyle="--",
        linewidth=1,
        label=f"Training maximum £{max(training_prices):.2f}",
    )
    percent = float(trend_report["percent_change"])
    axis.set_title(
        f"Expected move: {trend_report['trend']} ({percent:.2f}% versus the current price)"
    )
    axis.set_xlabel("Date")
    axis.set_ylabel("Price (GBP)")
    axis.legend(loc="best", fontsize=8)
    figure.autofmt_xdate()
    figure.tight_layout()
    figure.savefig(path, dpi=140)
    plt.close(figure)


def _save_score_chart(score_report: dict[str, object], path: Path) -> None:
    factors = dict(score_report["factors"])
    weights = dict(score_report["applied_weights"])
    names = list(factors)
    labels = [name.replace("_", " ") + f"\nweight {weights[name]:.2f}" for name in names]
    values = [float(factors[name]) for name in names]
    figure, axis = plt.subplots(figsize=(9, 4.8))
    axis.barh(labels, values, color="#1d4ed8")
    axis.set_xlim(0, 1)
    axis.set_xlabel("Normalized factor (1 is the better-value end)")
    score = float(score_report["best_value_score"])
    axis.set_title(f"Best-value score {score:.2f} / 100 ({score_report['score_basis']})")
    limitation = " ".join(str(item) for item in score_report["limitations"])
    figure.text(0.01, 0.01, limitation, fontsize=8, wrap=True, ha="left", va="bottom")
    figure.tight_layout(rect=(0, 0.08, 1, 1))
    figure.savefig(path, dpi=140)
    plt.close(figure)


def _as_datetime(value: object) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    return datetime.fromisoformat(str(value)[:10])
