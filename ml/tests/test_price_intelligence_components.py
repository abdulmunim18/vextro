"""Tests for anomaly detection, trend labels, and best-value scoring."""

from __future__ import annotations

import csv
from datetime import date, timedelta
from pathlib import Path

import pytest

from price_forecasting.anomaly import AnomalyConfig, detect_price_anomalies
from price_forecasting.best_value import score_best_value
from price_forecasting.trend import classify_price_trend

ML_ROOT = Path(__file__).resolve().parents[1]
CALENDAR_PATH = ML_ROOT / "datasets" / "price_daily_calendar_tesco_nescafe_300g.csv"


def _flat_series(start: date, days: int, price: float) -> list[dict[str, object]]:
    return [
        {"date": start + timedelta(days=offset), "price": price}
        for offset in range(days)
    ]


def test_constant_prices_have_no_anomalies() -> None:
    report = detect_price_anomalies(_flat_series(date(2024, 1, 1), 20, 5.0))

    assert report["summary"]["anomaly_count"] == 0
    assert report["summary"]["treated_as_data_error_count"] == 0
    assert report["summary"]["historical_minimum"] == 5.0
    assert report["summary"]["historical_maximum"] == 5.0


def test_repeated_small_changes_are_not_anomalies() -> None:
    price = 10.0
    rows = []
    for offset in range(12):
        rows.append({"date": date(2024, 1, 1) + timedelta(days=offset), "price": price})
        price *= 1.02
    report = detect_price_anomalies(rows)

    assert report["summary"]["anomaly_count"] == 0


def test_extremely_small_change_is_not_an_anomaly_even_when_z_is_large() -> None:
    prior = [0.0] * 7 + [0.05] * 7
    rows = [{"date": date(2024, 1, 1), "price": 100.0}]
    price = 100.0
    for offset, change in enumerate(prior, start=1):
        price = price * (1 + change / 100)
        rows.append({"date": date(2024, 1, 1) + timedelta(days=offset), "price": price})
    rows.append({"date": date(2024, 1, 16), "price": price * 1.002})
    report = detect_price_anomalies(rows)
    last = report["points"][-1]

    assert last["is_anomaly"] is False
    assert last["modified_z"] is not None
    assert abs(float(last["modified_z"])) > 3.5


def test_sudden_drop_is_a_discount_candidate_and_not_a_data_error() -> None:
    rows = _flat_series(date(2024, 1, 1), 12, 10.0)
    rows.append({"date": date(2024, 1, 13), "price": 7.5})
    report = detect_price_anomalies(rows)
    last = report["points"][-1]

    assert last["is_anomaly"] is True
    assert last["labels"] == ["unusual_decrease", "sudden_discount_candidate"]
    assert last["treated_as_data_error"] is False
    assert "data error" not in str(last["reason"]).lower() or "not" in str(last["reason"]).lower()


def test_sudden_increase_is_not_labeled_as_a_discount() -> None:
    rows = _flat_series(date(2024, 1, 1), 12, 10.0)
    rows.append({"date": date(2024, 1, 13), "price": 13.0})
    report = detect_price_anomalies(rows)
    last = report["points"][-1]

    assert "unusual_increase" in last["labels"]
    assert "sudden_discount_candidate" not in last["labels"]
    assert last["treated_as_data_error"] is False


def test_flat_window_floor_keeps_a_nine_percent_drop_and_flags_ten_percent() -> None:
    nine = _flat_series(date(2024, 1, 1), 12, 10.0)
    nine.append({"date": date(2024, 1, 13), "price": 9.1})
    ten = _flat_series(date(2024, 1, 1), 12, 10.0)
    ten.append({"date": date(2024, 1, 13), "price": 9.0})

    assert detect_price_anomalies(nine)["points"][-1]["is_anomaly"] is False
    flagged = detect_price_anomalies(ten)["points"][-1]
    assert flagged["is_anomaly"] is True
    assert flagged["treated_as_data_error"] is False


def test_missing_prices_stay_blank_and_the_next_change_uses_the_last_observation() -> None:
    rows = _flat_series(date(2024, 1, 1), 10, 10.0)
    rows.append({"date": date(2024, 1, 11), "price": None})
    rows.append({"date": date(2024, 1, 12), "price": None})
    rows.append({"date": date(2024, 1, 13), "price": 8.0})
    report = detect_price_anomalies(rows)
    missing = [point for point in report["points"] if point["direction"] == "missing"]
    drop = report["points"][-1]

    assert [point["price"] for point in missing] == [None, None]
    assert all(point["is_anomaly"] is False for point in missing)
    assert drop["previous_observed_price"] == 10.0
    assert drop["days_since_previous_observation"] == 3
    assert drop["is_anomaly"] is True
    assert "filled" not in str(missing[0]["reason"]).lower() or "not filled" in str(missing[0]["reason"]).lower()


def test_opposite_moves_close_together_are_unexpected_fluctuations() -> None:
    rows = _flat_series(date(2024, 1, 1), 12, 10.0)
    rows.extend(
        [
            {"date": date(2024, 1, 13), "price": 13.0},
            {"date": date(2024, 1, 14), "price": 13.0},
            {"date": date(2024, 1, 15), "price": 13.0},
            {"date": date(2024, 1, 16), "price": 10.0},
        ]
    )
    report = detect_price_anomalies(rows)
    flagged = report["anomalies"]

    assert [point["date"] for point in flagged] == ["2024-01-13", "2024-01-16"]
    assert all("unexpected_fluctuation" in point["labels"] for point in flagged)
    assert flagged[1]["treated_as_data_error"] is False


def test_a_reversal_outside_the_window_is_not_a_fluctuation() -> None:
    rows = _flat_series(date(2024, 1, 1), 12, 10.0)
    rows.append({"date": date(2024, 1, 13), "price": 13.0})
    for offset in range(10):
        rows.append({"date": date(2024, 1, 14) + timedelta(days=offset), "price": 13.0})
    rows.append({"date": date(2024, 1, 24), "price": 10.0})
    report = detect_price_anomalies(rows)

    assert all("unexpected_fluctuation" not in point["labels"] for point in report["anomalies"])


def test_duplicate_dates_and_non_positive_prices_are_rejected() -> None:
    with pytest.raises(ValueError, match="Duplicate"):
        detect_price_anomalies(
            [
                {"date": "2024-01-01", "price": 5},
                {"date": "2024-01-01", "price": 6},
            ]
        )
    with pytest.raises(ValueError, match="positive"):
        detect_price_anomalies([{"date": "2024-01-01", "price": 0}])


def test_custom_floor_can_flag_a_smaller_drop() -> None:
    rows = _flat_series(date(2024, 1, 1), 12, 10.0)
    rows.append({"date": date(2024, 1, 13), "price": 9.2})
    config = AnomalyConfig(flat_history_percent=8.0)
    report = detect_price_anomalies(rows, config)

    assert report["points"][-1]["is_anomaly"] is True


def test_trend_labels_use_the_threshold_and_the_percent_change() -> None:
    stable = classify_price_trend(100, [101])
    increasing = classify_price_trend(100, [110])
    decreasing = classify_price_trend(100, [80])
    boundary = classify_price_trend(100, [102], stability_threshold_percent=2)
    tighter = classify_price_trend(100, [102], stability_threshold_percent=1)

    assert stable["trend"] == "stable"
    assert stable["percent_change"] == pytest.approx(1.0)
    assert increasing["trend"] == "increasing"
    assert increasing["percent_change"] == pytest.approx(10.0)
    assert decreasing["trend"] == "decreasing"
    assert decreasing["percent_change"] == pytest.approx(-20.0)
    assert boundary["trend"] == "stable"
    assert tighter["trend"] == "increasing"
    assert "2 percent" in stable["threshold_reason"]


def test_trend_rejects_an_empty_forecast_and_a_non_positive_price() -> None:
    with pytest.raises(ValueError, match="at least one"):
        classify_price_trend(10, [])
    with pytest.raises(ValueError, match="positive"):
        classify_price_trend(0, [5])


def test_best_value_is_higher_at_the_historical_minimum() -> None:
    history = [5, 6, 7, 8, 9]
    cheap = score_best_value(5, history)
    expensive = score_best_value(9, history)

    assert cheap["score_basis"] == "historical_only"
    assert cheap["best_value_score"] > expensive["best_value_score"]
    assert cheap["competitor_prices"] is None
    assert any("competitor" in item.lower() for item in cheap["limitations"])


def test_constant_history_scores_the_neutral_middle() -> None:
    report = score_best_value(4, [4, 4, 4])

    assert report["factors"]["price_versus_history"] == 0.5
    assert report["factors"]["distribution_rank"] == 0.5
    assert report["best_value_score"] == pytest.approx(50)


def test_a_higher_forecast_raises_the_score() -> None:
    history = [5, 6, 7]
    rising = score_best_value(6, history, [7, 8])
    falling = score_best_value(6, history, [5, 4.5])

    assert rising["trend"] == "increasing"
    assert falling["trend"] == "decreasing"
    assert rising["best_value_score"] > falling["best_value_score"]


def test_weights_are_rescaled_when_a_factor_is_missing() -> None:
    report = score_best_value(5, [5, 6, 7])
    applied = report["applied_weights"]

    assert set(applied) == {"price_versus_history", "distribution_rank"}
    assert sum(applied.values()) == pytest.approx(1)
    assert "forecast_versus_current" in report["omitted_factors"]


def test_supplied_competitor_prices_are_used_and_none_are_invented() -> None:
    without = score_best_value(10, [10, 12])
    with_competitors = score_best_value(10, [10, 12], competitor_prices=[14])

    assert without["competitor_prices"] is None
    assert with_competitors["competitor_prices"] == [14]
    assert with_competitors["factors"]["competitor_position"] == pytest.approx(1)
    assert with_competitors["score_basis"] == "historical_and_competitors"
    assert score_best_value(10, [10, 12], competitor_prices=[])["competitor_prices"] is None


def test_bad_weights_and_bad_competitor_prices_are_rejected() -> None:
    with pytest.raises(ValueError, match="negative"):
        score_best_value(5, [5, 6], weights={"price_versus_history": -1})
    with pytest.raises(ValueError, match="Unknown"):
        score_best_value(5, [5, 6], weights={"not_a_factor": 1})
    with pytest.raises(ValueError, match="positive"):
        score_best_value(5, [5, 6], competitor_prices=[0])


def test_price_outside_the_history_is_clipped_to_the_factor_range() -> None:
    below = score_best_value(4, [5, 6, 7])
    above = score_best_value(9, [5, 6, 7])

    assert below["factors"]["price_versus_history"] == 1
    assert above["factors"]["price_versus_history"] == 0


def test_tesco_series_flags_the_large_moves_and_leaves_the_smaller_drop() -> None:
    with CALENDAR_PATH.open(newline="", encoding="utf-8") as handle:
        observations = []
        for row in csv.DictReader(handle):
            price = None if row["price_status"] != "observed" else float(row["price"])
            observations.append({"date": row["date"], "price": price})
    report = detect_price_anomalies(observations)
    anomalies = {point["date"]: point for point in report["anomalies"]}

    assert set(anomalies) == {"2024-01-23", "2024-02-20", "2024-02-24", "2024-04-03"}
    assert anomalies["2024-01-23"]["labels"] == [
        "unusual_decrease",
        "sudden_discount_candidate",
    ]
    assert "unexpected_fluctuation" in anomalies["2024-02-20"]["labels"]
    assert "unexpected_fluctuation" in anomalies["2024-02-24"]["labels"]
    assert "sudden_discount_candidate" in anomalies["2024-04-03"]["labels"]
    assert all(point["treated_as_data_error"] is False for point in report["points"])
    march_drop = next(point for point in report["points"] if point["date"] == "2024-03-19")
    assert march_drop["is_anomaly"] is False
    missing = [point["date"] for point in report["points"] if point["direction"] == "missing"]
    assert missing == [
        "2024-01-14",
        "2024-01-26",
        "2024-01-27",
        "2024-02-02",
        "2024-02-03",
        "2024-03-14",
        "2024-03-23",
    ]
