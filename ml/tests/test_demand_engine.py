"""Module 6.9: the demand engine and the stock advice built on it."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from demand_forecasting import engine
from demand_forecasting.events import pakistan_events
from demand_forecasting.service import advise_inventory

START = date(2026, 3, 2)  # a Monday
WEEK = np.array([20, 18, 16, 18, 24, 40, 0], dtype=float)  # closed on Sundays


def _weekly_sales(days: int, seed: int = 3) -> list[dict[str, object]]:
    noise = np.random.default_rng(seed).integers(-2, 3, days)
    values = np.maximum(np.resize(WEEK, days) + noise * (np.resize(WEEK, days) > 0), 0)
    return [
        {"sale_date": START + timedelta(days=offset), "quantity": int(units)}
        for offset, units in enumerate(values)
        if units > 0
    ]


def test_a_weekly_pattern_is_found_and_beats_the_flat_average() -> None:
    values = np.resize(WEEK, 182)
    result = engine.forecast_demand(values, START, 14, margin=0.0)

    assert result.method in {"last_week", "weekday_mean", "combined", "holt_winters", "sarima"}
    assert result.validation_windows == 6 and result.test_windows == 2
    assert result.test_metrics[result.method]["mae"] < result.test_metrics["moving_average"]["mae"]
    assert result.daily[6] == pytest.approx(0, abs=1)  # next Sunday
    assert result.daily[5] == pytest.approx(40, abs=2)  # next Saturday


def test_a_short_history_uses_an_average_and_says_it_was_not_evaluated() -> None:
    result = engine.forecast_demand([3, 4, 5, 3, 4, 5, 3, 4, 5, 3], START, 30, margin=0.0)

    assert result.method == "moving_average"
    assert result.validation_windows == 0
    assert result.test_metrics == {}
    assert "too short" in result.reason
    assert len(result.daily) == 30


def test_the_forecast_can_run_past_the_evaluation_horizon() -> None:
    result = engine.forecast_demand(np.resize(WEEK, 120), START, 7, forecast_days=45, margin=0.0)
    assert len(result.daily) == 45


def test_a_slow_mover_is_not_forecast_as_zero() -> None:
    values = np.zeros(140)
    values[::9] = 4
    forecast = engine.predict("croston", values, START, 14)
    assert forecast is not None and 0.3 < forecast.mean() < 0.6

    result = engine.forecast_demand(values, START, 14, margin=0.0)
    assert sum(result.daily) > 2


def test_the_calendar_lifts_future_event_days_only_after_it_saw_the_effect() -> None:
    def events(days):
        return {"eid_shopping": np.array([day.day <= 7 for day in days])}

    dates = [START + timedelta(days=offset) for offset in range(150)]
    values = np.array([30.0 if day.day <= 7 else 10.0 for day in dates])
    forecast = engine.predict("calendar", values, START, 60, events)
    future = [START + timedelta(days=150 + step) for step in range(60)]
    on_event = [value for day, value in zip(future, forecast) if day.day <= 7]
    otherwise = [value for day, value in zip(future, forecast) if day.day > 7]

    assert np.mean(on_event) > 1.8 * np.mean(otherwise)
    # Without any past event day there is nothing to learn from.
    assert engine.predict("calendar", values, START, 14, lambda days: {"eid_shopping": np.zeros(len(list(days)), bool)}) is None


def test_the_pakistan_calendar_marks_the_days_before_eid() -> None:
    flags = pakistan_events([date(2026, 5, 20), date(2026, 7, 15), date(2026, 8, 14), date(2026, 3, 1)])
    assert flags["eid_shopping"].tolist() == [True, False, False, False]
    assert flags["national_holiday"].tolist() == [False, False, True, False]
    assert flags["ramadan"].tolist() == [False, False, False, True]


def test_a_margin_keeps_the_combined_forecast_unless_another_is_clearly_better() -> None:
    errors = {"combined": 10.0, "sarima": 9.5}
    assert engine.choose(errors, 0.0) == "sarima"
    assert engine.choose(errors, 0.1) == "combined"
    assert engine.choose({"combined": 10.0, "last_week": 0.0}, 1.0) == "combined"


def test_without_selection_every_past_window_measures_the_combined_forecast() -> None:
    result = engine.forecast_demand(np.resize(WEEK, 182), START, 14, margin=1.0)

    assert result.method == "combined"
    assert result.validation_windows == 0 and result.test_windows == 8
    assert result.validation_total_error == {}
    assert set(result.test_metrics) == {"combined", "last_week", "moving_average"}
    assert "did not forecast better" in result.reason


def test_the_weekly_safety_rule_counts_runs_of_high_or_low_days() -> None:
    errors = [np.ones(7), -np.ones(7)]  # a whole week high, then a whole week low

    assert engine.error_spread(errors, "daily") == pytest.approx(1.0)
    assert engine.error_spread(errors, "weekly") == pytest.approx(7 ** 0.5)
    # Windows shorter than a week have only daily errors to offer.
    assert engine.error_spread([np.ones(3)], "weekly") == pytest.approx(1.0)


def test_stock_advice_follows_the_forecast_and_reports_its_own_backtest() -> None:
    sales = _weekly_sales(168)
    last = sales[-1]["sale_date"]
    advice = advise_inventory(
        7,
        sales=sales,
        current_stock=30,
        lead_time_days=7,
        planning_days=7,
        horizon_days=14,
        forecast_method="auto",
        as_of=last,
    )

    assert advice["model_version"] == "demand-engine-v2"
    assert advice["confidence_scope"] == "product_backtest"
    assert advice["backtest"]["method"] == advice["selected_model_name"]
    assert {"last_week", "moving_average"} <= set(advice["backtest"]["metrics"])
    assert len(advice["daily_forecast"]) == 14
    assert advice["expected_units"] == pytest.approx(sum(advice["daily_forecast"]), abs=1e-4)
    assert advice["forecast_start"] == (last + timedelta(days=1)).isoformat()
    assert advice["reorder_point"] == pytest.approx(
        sum(advice["daily_forecast"][:7]) + advice["safety_stock"], abs=1e-4
    )
    assert advice["stock_status"] == "below_reorder_point"
    assert advice["recommended_order_quantity"] > 0


def test_missing_days_and_old_data_are_reported() -> None:
    sales = _weekly_sales(70) + [
        {"sale_date": row["sale_date"] + timedelta(days=110), "quantity": row["quantity"]}
        for row in _weekly_sales(30)
    ]
    advice = advise_inventory(
        7,
        sales=sales,
        current_stock=5,
        lead_time_days=3,
        forecast_method="auto",
        as_of=date(2026, 9, 1),
    )

    warnings = " ".join(advice["preprocessing"]["warnings"])
    assert advice["preprocessing"]["longest_run_without_sales"] >= 40
    assert "sales file is missing" in warnings
    assert "days old" in warnings
    assert advice["forecast_start"] == "2026-09-02"
