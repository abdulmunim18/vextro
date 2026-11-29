"""Safety stock, reorder point, and stock alerts."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd
import pytest

from demand_forecasting.inventory import (
    calculate_inventory,
    demand_statistics,
    field_availability,
    safety_stock,
    stock_alert,
    z_score,
)


def test_worked_example_reaches_a_reorder_point_of_65() -> None:
    service_level = 0.95
    deviation = 15 / (z_score(service_level) * math.sqrt(5))
    result = calculate_inventory(
        average_daily_demand=10,
        std_daily_demand=deviation,
        current_stock=40,
        lead_time_days=5,
        service_level=service_level,
        planning_days=0,
        method="average",
    )
    assert result["expected_demand_during_lead_time"] == pytest.approx(50)
    assert result["safety_stock"] == pytest.approx(15)
    assert result["reorder_point"] == pytest.approx(65)
    assert result["target_stock"] == pytest.approx(65)
    assert result["suggested_order_quantity"] == pytest.approx(25)
    assert result["suggested_order_quantity"] != pytest.approx(result["reorder_point"])
    assert result["alert"] == "below_reorder_point"


def test_stock_positions_cover_below_at_and_above() -> None:
    assert stock_alert(64, 65) == "below_reorder_point"
    assert stock_alert(65, 65) == "at_reorder_point"
    assert stock_alert(66, 65) == "above_reorder_point"


def test_zero_demand_does_not_create_a_reorder_point() -> None:
    stats = demand_statistics([0, 0, 0, 0])
    result = calculate_inventory(
        average_daily_demand=stats["average_daily_demand"],
        std_daily_demand=stats["std_daily_demand"],
        current_stock=4,
        lead_time_days=5,
        planning_days=0,
        method="average",
    )
    assert result["safety_stock"] == 0
    assert result["reorder_point"] == 0
    assert result["suggested_order_quantity"] == 0
    assert result["alert"] == "above_reorder_point"


def test_high_demand_raises_the_reorder_point_above_low_demand() -> None:
    shared = {"std_daily_demand": 1, "current_stock": 0, "lead_time_days": 7, "planning_days": 0, "method": "average"}
    high = calculate_inventory(average_daily_demand=20, **shared)
    low = calculate_inventory(average_daily_demand=1, **shared)
    assert high["reorder_point"] > low["reorder_point"]


def test_a_longer_lead_time_raises_safety_stock() -> None:
    short = safety_stock(2, 1, 0.95)
    long = safety_stock(2, 30, 0.95)
    assert long > short
    assert long == pytest.approx(short * math.sqrt(30))


def test_a_sudden_forecast_increase_raises_the_forecast_reorder_point() -> None:
    result = calculate_inventory(
        average_daily_demand=1,
        std_daily_demand=0.2,
        forecast=[10, 10, 10, 10, 10],
        current_stock=8,
        lead_time_days=5,
        planning_days=0,
        method="forecast",
    )
    assert result["expected_demand_during_lead_time_forecast"] == pytest.approx(50)
    assert result["expected_demand_during_lead_time_average"] == pytest.approx(5)
    assert result["reorder_point_forecast"] > result["reorder_point_average"]
    assert result["reorder_point"] == pytest.approx(result["reorder_point_forecast"])
    assert result["alert"] == "below_reorder_point"


def test_low_stock_orders_the_gap_to_the_target() -> None:
    result = calculate_inventory(
        average_daily_demand=4,
        std_daily_demand=1,
        current_stock=0,
        lead_time_days=6,
        planning_days=7,
        service_level=0.95,
        method="average",
    )
    assert result["alert"] == "below_reorder_point"
    assert result["target_stock"] > result["reorder_point"]
    assert result["suggested_order_quantity"] == pytest.approx(result["target_stock"])
    assert result["safety_stock"] == pytest.approx(z_score(0.95) * 1 * math.sqrt(6))
    assert result["target_safety_stock"] == pytest.approx(z_score(0.95) * 1 * math.sqrt(13))


def test_stock_at_the_reorder_point_can_still_have_an_order_up_to_gap() -> None:
    result = calculate_inventory(
        average_daily_demand=4,
        std_daily_demand=1,
        current_stock=0,
        lead_time_days=6,
        planning_days=7,
        method="average",
    )
    at_point = calculate_inventory(
        average_daily_demand=4,
        std_daily_demand=1,
        current_stock=result["reorder_point"],
        lead_time_days=6,
        planning_days=7,
        method="average",
    )
    assert at_point["alert"] == "at_reorder_point"
    assert at_point["suggested_order_quantity"] == pytest.approx(at_point["target_stock"] - at_point["reorder_point"])
    assert at_point["suggested_order_quantity"] > 0


def test_missing_inventory_inputs_do_not_invent_a_recommendation() -> None:
    missing_stock = calculate_inventory(
        average_daily_demand=3,
        std_daily_demand=1,
        current_stock=None,
        lead_time_days=7,
        method="average",
    )
    missing_lead = calculate_inventory(
        average_daily_demand=3,
        std_daily_demand=1,
        current_stock=8,
        lead_time_days=None,
        method="average",
    )
    assert missing_stock["alert"] == "unknown"
    assert missing_stock["reorder_point"] is None
    assert "current_stock" in missing_stock["missing_fields"]
    assert missing_lead["suggested_order_quantity"] is None
    assert "lead_time_days" in missing_lead["missing_fields"]


def test_a_higher_service_level_raises_the_z_score_and_safety_stock() -> None:
    assert z_score(0.99) > z_score(0.95) > z_score(0.90)
    assert safety_stock(2, 9, 0.99) > safety_stock(2, 9, 0.95)


def test_negative_stock_and_an_invalid_service_level_are_rejected() -> None:
    with pytest.raises(ValueError):
        calculate_inventory(
            average_daily_demand=1,
            std_daily_demand=1,
            current_stock=-1,
            lead_time_days=1,
            method="average",
        )
    with pytest.raises(ValueError):
        z_score(1)


def test_sales_file_fields_are_not_marked_present_when_absent() -> None:
    available = field_availability(["ProductID", "OrderDate", "Quantity", "TotalAmount"])
    assert available["sales_file_matches"]["product_id"] == ["ProductID"]
    assert available["sales_file_matches"]["current_stock"] == []
    assert available["sales_file_matches"]["lead_time"] == []
    assert available["sales_file_matches"]["service_level"] == []
    assert available["postgresql_queried"] is False


def test_saved_earbuds_recommendation_labels_stock_as_an_example() -> None:
    report_path = Path(__file__).resolve().parents[1] / "artifacts" / "demand_forecasting" / "inventory" / "recommendations.json"
    panel_path = Path(__file__).resolve().parents[1] / "artifacts" / "demand_forecasting" / "prepared" / "daily_demand.csv"
    if not report_path.is_file() or not panel_path.is_file():
        pytest.skip("The inventory recommendation has not been written.")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    product = report["product"]
    calculation = product["calculation"]
    assert product["input_sources"]["current_stock"] == "example_assumption"
    assert product["input_sources"]["lead_time_days"] == "example_assumption"
    assert product["input_sources"]["average_daily_demand"] == "measured_daily_series"
    assert calculation["reorder_point"] == pytest.approx(
        calculation["expected_demand_during_lead_time"] + calculation["safety_stock"]
    )
    assert calculation["suggested_order_quantity"] == pytest.approx(
        calculation["target_stock"] - calculation["inventory_position"]
    )
    assert calculation["suggested_order_quantity"] != pytest.approx(calculation["reorder_point"])
    demand = pd.read_csv(panel_path)
    measured = demand.loc[demand["product_id"].eq("P00001"), "daily_demand"]
    assert calculation["average_daily_demand"] == pytest.approx(round(float(measured.mean()), 6))
    assert report["formula_illustration"]["calculation"]["reorder_point"] == 65
    missing = next(row for row in report["scenarios"] if row["scenario"] == "missing_current_stock")
    assert missing["calculation"]["alert"] == "unknown"
    assert missing["calculation"]["reorder_point"] is None
