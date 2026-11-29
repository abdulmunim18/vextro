"""Baseline rules and the chronological forecast split."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from demand_forecasting.forecast import (
    _forecast_from_history,
    _metric_values,
    evaluate_demand,
    forecast_saved_model,
)


def _panel(rows: int = 80) -> pd.DataFrame:
    dates = pd.date_range("2024-01-01", periods=rows, freq="D")
    records = []
    for index, day in enumerate(dates):
        if index < 50:
            split = "train"
        elif index < 65:
            split = "validation"
        else:
            split = "test"
        records.append(
            {
                "product_id": "A",
                "product_name": "Item A",
                "date": day,
                "daily_demand": float((index % 5) + 1),
                "split": split,
            }
        )
    return pd.DataFrame(records)


def test_naive_and_seasonal_naive_use_only_the_history() -> None:
    history = pd.Series([1, 2, 3, 4, 5], index=pd.date_range("2024-01-01", periods=5, freq="D"), dtype=float)
    naive, _, _, _ = _forecast_from_history(history, {"method": "naive"}, 3)
    seasonal, _, _, _ = _forecast_from_history(history, {"method": "seasonal_naive", "period": 3}, 4)
    mean, _, _, _ = _forecast_from_history(history, {"method": "historical_mean"}, 2)
    assert naive.tolist() == [5, 5, 5]
    assert seasonal.tolist() == [3, 4, 5, 3]
    assert mean.tolist() == [3, 3]


def test_percentage_errors_skip_zero_actuals_and_smape_accepts_them() -> None:
    metrics = _metric_values(
        pd.Series([0, 2, 4]).to_numpy(dtype=float),
        pd.Series([0, 4, 4]).to_numpy(dtype=float),
    )
    assert metrics["mae"] == pytest.approx(2 / 3)
    assert metrics["rmse"] == pytest.approx((4 / 3) ** 0.5)
    assert metrics["mape"] == pytest.approx(50)
    assert metrics["smape"] == pytest.approx(200 * (2 / 6) / 3)
    assert metrics["zero_actual_days"] == 1


def test_validation_forecast_ignores_later_actuals(tmp_path) -> None:
    frame = _panel()
    result = evaluate_demand(
        frame,
        horizon=4,
        nonseasonal_orders=((0, 0, 0),),
        seasonal_orders=(),
        seasonal_naive_periods=(7,),
        extend_on_residual_acf=False,
        model_dir=tmp_path,
        source_columns=["OrderDate", "Quantity", "Discount"],
    )
    summary = result["summary"]
    assert summary["selection"]["fit_rows"] == "train"
    assert summary["test"]["fit_rows"] == "train+validation"
    assert summary["external_regressors"]["sarimax_fit"] is False
    assert summary["external_regressors"]["aligned_external_regressors"] == []
    assert summary["selection"]["origin_date"] < summary["selection"]["first_forecast_date"]
    assert summary["test"]["origin_date"] < summary["test"]["first_forecast_date"]
    train_mean = float(frame.loc[frame["split"].eq("train"), "daily_demand"].mean())
    mean_forecast = result["forecasts"].loc[
        result["forecasts"]["window"].eq("validation") & result["forecasts"]["model"].eq("historical_mean"),
        "forecast",
    ]
    assert mean_forecast.tolist() == pytest.approx([train_mean] * 4)
    changed = frame.copy()
    changed.loc[changed["split"].eq("validation"), "daily_demand"] = 50
    changed_result = evaluate_demand(
        changed,
        horizon=4,
        nonseasonal_orders=((0, 0, 0),),
        seasonal_orders=(),
        seasonal_naive_periods=(7,),
        extend_on_residual_acf=False,
        source_columns=["OrderDate", "Quantity"],
    )
    changed_forecast = changed_result["forecasts"].loc[
        changed_result["forecasts"]["window"].eq("validation") & changed_result["forecasts"]["model"].eq("historical_mean"),
        "forecast",
    ]
    assert changed_forecast.tolist() == pytest.approx([train_mean] * 4)
    saved = forecast_saved_model(tmp_path / "A.pkl", 7)
    assert saved["horizon_day"].tolist() == [1, 2, 3, 4, 5, 6, 7]
    assert saved["date"].iloc[0] > frame["date"].max().strftime("%Y-%m-%d")


def test_saved_product_forecast_matches_the_evaluation_file() -> None:
    evaluation = Path(__file__).resolve().parents[1] / "artifacts" / "demand_forecasting" / "forecast" / "evaluation.json"
    forecasts = evaluation.with_name("forecasts.csv")
    if not evaluation.is_file() or not forecasts.is_file():
        pytest.skip("The demand forecast artifacts have not been written.")
    report = json.loads(evaluation.read_text(encoding="utf-8"))
    frame = pd.read_csv(forecasts)
    scored = frame.loc[
        frame["window"].eq("test") & frame["model"].eq("historical_mean") & frame["horizon_day"].le(30)
    ]
    mae = float((scored["actual"] - scored["forecast"]).abs().mean())
    stored = next(row for row in report["test"]["models"] if row["name"] == "historical_mean")
    assert round(mae, 6) == stored["by_horizon"]["30"]["mae"]
    assert report["selection"]["selected_sarima"]["name"] == "sarima_(1, 0, 1)x(1, 0, 0, 7)_trend_c"
    assert report["selection"]["recommended_model"] == "sarima_(1, 0, 1)x(1, 0, 0, 7)_trend_c"
    assert report["test"]["origin_date"] == "2024-03-30"
    assert report["test"]["first_forecast_date"] == "2024-03-31"
    assert report["external_regressors"]["sarimax_fit"] is False
    assert len(list((evaluation.parent / "models").glob("*.pkl"))) == 50
