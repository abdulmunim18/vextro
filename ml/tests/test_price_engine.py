"""Tests for the price forecasting engine (module 6.4)."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from price_forecasting import engine, forecasters, lstm, metrics
from price_forecasting.series import build_daily_series

START = date(2025, 1, 1)


def series(values):
    return build_daily_series([(START + timedelta(days=i), v) for i, v in enumerate(values)])


def test_daily_series_takes_the_cheapest_price_and_fills_only_short_gaps() -> None:
    built = build_daily_series(
        [
            (START, 100),
            (START, 90),  # cheapest offer of the day wins
            (START + timedelta(days=10), 80),  # 9 missing days: a long gap
            (START + timedelta(days=12), 82, "demo_seed"),
        ]
    )
    assert built.start_date == START + timedelta(days=10)
    assert list(built.values) == [80, 80, 82]
    assert built.filled_days == 1
    assert built.non_scraped_days == 1

    kept = build_daily_series([(START, 90), (START + timedelta(days=10), 80)], keep_latest_stretch=False)
    assert len(kept) == 11 and kept.values[5] == 90


def test_metrics_are_computed_from_the_given_values() -> None:
    actual, predicted = [100.0, 200.0], [110.0, 180.0]
    assert metrics.mae(actual, predicted) == pytest.approx(15)
    assert metrics.rmse(actual, predicted) == pytest.approx(np.sqrt(250))
    assert metrics.wape(actual, predicted) == pytest.approx(10)
    assert metrics.relative_mae([10, 20], [20, 40]) == pytest.approx(0.5)
    assert metrics.relative_mae([0], [0]) == 1.0
    assert metrics.relative_mae([1], [0]) is None


def test_validation_target_days_never_overlap_test_target_days() -> None:
    for length in (28, 56, 90, 200, 365):
        for horizon in (7, 14, 30):
            window = engine.backtest_horizon(length, horizon)
            if not window:
                continue
            validation, test = engine.backtest_origins(length, window)
            assert validation and test
            validation_days = {day for origin in validation for day in range(origin, origin + window)}
            test_days = {day for origin in test for day in range(origin, origin + window)}
            assert not validation_days & test_days
            assert max(validation_days) < min(test_days)
            assert max(test_days) == length - 1


def test_no_model_sees_prices_after_its_forecast_origin(monkeypatch: pytest.MonkeyPatch) -> None:
    values = np.arange(100.0, 190.0)  # day i costs 100 + i
    seen: list[int] = []

    def spy(history, horizon):
        # The history must be exactly the first len(history) days.
        assert np.array_equal(history, values[: len(history)])
        seen.append(len(history))
        return np.repeat(history[-1], horizon)

    monkeypatch.setitem(forecasters.STATISTICAL_FORECASTERS, "spy", spy)
    engine.forecast_batch({"a": series(values)}, horizon=7)
    validation, test = engine.backtest_origins(len(values), 7)
    assert sorted(seen) == sorted(validation + test + [len(values)])


@pytest.mark.parametrize("horizon", [7, 14, 30])
def test_a_trend_is_forecast_forward_at_every_horizon(horizon: int) -> None:
    values = 1000 + 3.0 * np.arange(160)
    batch = engine.forecast_batch({"rising": series(values)}, horizon=horizon)
    item = batch.series["rising"]
    assert not item.is_baseline
    assert len(item.predictions) == horizon
    assert item.dates[0] == START + timedelta(days=160)
    assert item.predictions[-1] == pytest.approx(values[-1] + 3 * horizon, rel=0.005)
    assert item.test_metrics[batch.selected_model]["mae"] < item.test_metrics["naive"]["mae"]


def test_a_weekly_pattern_is_not_replaced_by_the_last_price() -> None:
    days = np.arange(120)
    values = np.where(days % 7 >= 5, 540.0, 500.0)
    batch = engine.forecast_batch({"weekly": series(values)}, horizon=14)
    item = batch.series["weekly"]
    assert not item.is_baseline
    assert len(set(round(v) for v in item.predictions)) == 2
    assert item.predictions == pytest.approx(list(np.where((days[-1] + 1 + np.arange(14)) % 7 >= 5, 540, 500)), abs=1)


def test_a_constant_price_stays_on_the_baseline() -> None:
    batch = engine.forecast_batch({"flat": series(np.full(90, 5.4))}, horizon=14)
    item = batch.series["flat"]
    assert item.is_baseline and item.price_changes == 0
    assert item.predictions == [pytest.approx(5.4)] * 14
    assert engine.confidence(item, 14)[1] == "low"
    assert "stays the same" in batch.selection_reason


def test_the_baseline_is_kept_unless_the_gain_is_large_and_consistent() -> None:
    scores = {"naive": 1.0, "drift": 0.5, "arima": 0.97}
    # drift looks best but not consistently; arima improves by less than 5%.
    assert engine._select(scores, {"drift": 0.6, "arima": 1.0})[0] == "naive"
    assert engine._select(scores, {"drift": 0.99, "arima": 1.0})[0] == "drift"


def test_improvement_certainty_ignores_trivial_losses_but_not_lucky_windows() -> None:
    def records(model_errors: list[float], naive_errors: list[float]):
        built, baseline = [], {}
        for origin, (model, last) in enumerate(zip(model_errors, naive_errors)):
            actual = np.full(7, 100.0)
            built.append(engine._Record("p", "validation", origin, "m", actual, actual + model))
            baseline[("p", origin)] = actual + last
        return built, baseline

    # Tiny losses where the price did not move, large gains where it did.
    steady = engine._improvement_confidence(*records([0.1] * 6 + [2.0] * 6, [0.0] * 6 + [10.0] * 6))
    # One window carries the whole improvement.
    lucky = engine._improvement_confidence(*records([1.0] * 11 + [0.0], [0.9] * 11 + [30.0]))
    assert steady > 0.99
    assert lucky < 0.95


def test_days_between_the_last_price_and_the_start_date_are_skipped() -> None:
    values = 100 + 2.0 * np.arange(90)
    built = series(values)
    start = built.end_date + timedelta(days=3)  # stale by two days
    batch = engine.forecast_batch({"a": built}, horizon=5, start_dates={"a": start})
    item = batch.series["a"]
    assert item.dates == [start + timedelta(days=i) for i in range(5)]
    assert item.predictions[0] == pytest.approx(values[-1] + 2 * 3, rel=0.002)


def test_forecasts_cannot_run_far_outside_the_observed_prices() -> None:
    steep = np.linspace(1000, 100, 60)
    bounded = engine.bounded(forecasters.drift(steep, 30), steep)
    assert bounded.min() >= 100 * (1 - engine.PRICE_BAND) - 1e-9


def test_intervals_contain_the_forecast_and_report_coverage() -> None:
    rng = np.random.default_rng(3)
    values = 500 + 1.5 * np.arange(150) + rng.normal(0, 5, 150)
    batch = engine.forecast_batch({"noisy": series(values)}, horizon=14)
    item = batch.series["noisy"]
    assert all(low <= mid <= high for low, mid, high in zip(item.lower, item.predictions, item.upper))
    assert item.interval_coverage is not None and 0.4 <= item.interval_coverage <= 1


def test_selection_is_shared_across_series_and_short_ones_are_reported() -> None:
    batch = engine.forecast_batch(
        {"up": series(100 + np.arange(90.0)), "short": series(np.arange(1, 11.0))},
        horizon=7,
    )
    assert set(batch.series) == {"up"}
    assert "short" in batch.skipped
    with pytest.raises(engine.InsufficientHistory):
        engine.forecast_batch({"short": series(np.arange(1, 11.0))}, horizon=7)


@pytest.mark.skipif(not lstm.is_available(), reason="PyTorch is not installed")
def test_lstm_round_trip_and_inverse_scaling(tmp_path) -> None:
    rng = np.random.default_rng(0)
    config = lstm.LstmConfig(window=14, horizon=7, hidden_size=16, max_epochs=40, patience=10, batch_size=64)
    # Many series that all grow 1% a day, at very different price levels.
    windows = [
        lstm.make_windows(level * 1.01 ** np.arange(60) * (1 + rng.normal(0, 0.001, 60)), 14, 7)
        for level in (3, 50, 900, 20000, 300000)
        for _ in range(4)
    ]
    history = np.concatenate([w[0] for w in windows])
    future = np.concatenate([w[1] for w in windows])
    model = lstm.GlobalLstm(config)
    order = rng.permutation(len(history))
    cut = int(len(order) * 0.9)
    model.fit((history[order[:cut]], future[order[:cut]]), (history[order[cut:]], future[order[cut:]]))
    # The scaler is the standard deviation of training log ratios only.
    expected = np.std(np.log(history[order[:cut]] / history[order[:cut]][:, -1:]))
    assert model.scale == pytest.approx(expected)

    model.save(tmp_path / "lstm", {"note": "test"})
    loaded = lstm.GlobalLstm.load(tmp_path / "lstm")
    for level in (10.0, 100000.0):
        past = level * 1.01 ** np.arange(14)
        predicted = loaded.predict(past, 10)  # longer than the trained 7: recursive
        assert predicted == pytest.approx(model.predict(past, 10))
        expected_future = past[-1] * 1.01 ** np.arange(1, 11)
        assert np.max(np.abs(predicted / expected_future - 1)) < 0.03


def test_engine_loads_no_lstm_when_the_artifact_is_missing(tmp_path) -> None:
    assert engine.load_lstm(tmp_path) is None
