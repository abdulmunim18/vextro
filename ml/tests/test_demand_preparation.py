"""Rules for the daily demand panel. No forecast is fit."""

from __future__ import annotations

import pandas as pd
import pytest

from demand_forecasting.inspect import DEFAULT_CSV
from demand_forecasting.prepare import prepare_sales_file, prepare_transactions


def _orders(rows: list[tuple[str, str, str, int, str]]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "OrderID": order_id,
                "OrderDate": order_date,
                "ProductID": product_id,
                "ProductName": product_id,
                "Quantity": quantity,
                "OrderStatus": status,
            }
            for order_id, order_date, product_id, quantity, status in rows
        ]
    )


def test_same_day_lines_sum_and_a_gap_is_zero_only_on_an_operating_day() -> None:
    prepared = prepare_transactions(
        _orders(
            [
                ("1", "2024-01-01", "A", 5, "Delivered"),
                ("2", "2024-01-01", "A", 3, "Delivered"),
                ("3", "2024-01-03", "A", 7, "Delivered"),
                ("4", "2024-01-01", "B", 1, "Delivered"),
                ("6", "2024-01-02", "B", 4, "Delivered"),
                ("5", "2024-01-03", "B", 2, "Delivered"),
            ]
        )
    )
    panel = prepared["panel"]
    product_a = panel.loc[panel["product_id"].eq("A"), ["date", "daily_demand", "demand_source"]]
    assert list(product_a["daily_demand"]) == [8, 0, 7]
    assert list(product_a["demand_source"]) == ["observed", "zero_on_operating_day", "observed"]
    assert panel.loc[panel["product_id"].eq("B"), "daily_demand"].tolist() == [1, 4, 2]


def test_a_day_with_no_orders_is_not_stored_as_zero() -> None:
    prepared = prepare_transactions(
        _orders(
            [
                ("1", "2024-01-01", "A", 4, "Delivered"),
                ("2", "2024-01-03", "A", 2, "Delivered"),
            ]
        )
    )
    dates = prepared["panel"]["date"].dt.strftime("%Y-%m-%d").tolist()
    assert dates == ["2024-01-01", "2024-01-03"]
    assert prepared["report"]["calendar"]["product_days_left_out_because_the_day_had_no_orders"] == 1


def test_days_before_a_product_appears_are_not_filled() -> None:
    prepared = prepare_transactions(
        _orders(
            [
                ("1", "2024-01-01", "A", 4, "Delivered"),
                ("2", "2024-01-02", "B", 2, "Delivered"),
            ]
        )
    )
    product_b = prepared["panel"].loc[prepared["panel"]["product_id"].eq("B")]
    assert product_b["date"].dt.strftime("%Y-%m-%d").tolist() == ["2024-01-02"]
    assert int(product_b["daily_demand"].iloc[0]) == 2


def test_cancelled_and_returned_quantities_are_excluded() -> None:
    prepared = prepare_transactions(
        _orders(
            [
                ("1", "2024-01-01", "A", 5, "Delivered"),
                ("2", "2024-01-01", "A", 9, "Cancelled"),
                ("3", "2024-01-01", "A", 4, "Returned"),
                ("4", "2024-01-01", "A", 1, "Shipped"),
                ("5", "2024-01-01", "A", 2, "Pending"),
            ]
        )
    )
    assert prepared["panel"]["daily_demand"].tolist() == [8]
    assert prepared["report"]["cleaning"]["disposition_counts"]["excluded_status"] == 2


def test_invalid_quantities_and_repeated_order_ids_are_counted() -> None:
    frame = _orders(
        [
            ("1", "2024-01-01", "A", 5, "Delivered"),
            ("1", "2024-01-01", "A", 5, "Delivered"),
            ("2", "2024-01-01", "A", -3, "Delivered"),
            ("3", "2024-01-02", "A", 0, "Delivered"),
            ("4", "not-a-date", "A", 2, "Delivered"),
        ]
    )
    frame.loc[len(frame)] = {
        "OrderID": "5",
        "OrderDate": "2024-01-03",
        "ProductID": "A",
        "ProductName": "A",
        "Quantity": "many",
        "OrderStatus": "Delivered",
    }
    prepared = prepare_transactions(frame)
    cleaning = prepared["report"]["cleaning"]
    assert cleaning["exact_duplicate_rows_removed"] == 1
    assert cleaning["order_ids_with_more_than_one_row"] == 0
    assert prepared["panel"]["daily_demand"].sum() == 5
    counts = cleaning["disposition_counts"]
    assert counts["negative_quantity"] == 1
    assert counts["zero_quantity"] == 1
    assert counts["invalid_date"] == 1
    assert counts["invalid_quantity"] == 1


def test_a_repeated_order_id_is_removed_rather_than_summed() -> None:
    prepared = prepare_transactions(
        _orders(
            [
                ("9", "2024-01-01", "A", 5, "Delivered"),
                ("9", "2024-01-01", "A", 1, "Delivered"),
                ("10", "2024-01-01", "B", 2, "Delivered"),
            ]
        )
    )
    assert prepared["report"]["cleaning"]["rows_removed_because_the_order_id_was_repeated"] == 2
    assert prepared["panel"].loc[prepared["panel"]["product_id"].eq("A")].empty
    assert prepared["panel"].loc[prepared["panel"]["product_id"].eq("B"), "daily_demand"].tolist() == [2]


def test_the_real_sales_file_splits_by_date_without_overlap() -> None:
    if not DEFAULT_CSV.is_file():
        pytest.skip("Amazon.csv is not in the local kagglehub cache")
    report = prepare_sales_file()
    parts = report["split"]["parts"]
    assert [part["split"] for part in parts] == ["train", "validation", "test"]
    assert parts[0]["last_date"] < parts[1]["first_date"] < parts[2]["first_date"]
    assert parts[1]["last_date"] < parts[2]["first_date"]
    calendar = report["calendar"]
    assert calendar["daily_demand_sum"] == calendar["demand_line_quantity_sum"]
    assert calendar["span_days_with_no_recorded_order"] == 0
    assert calendar["product_days_left_out_because_the_day_had_no_orders"] == 0
    assert report["cleaning"]["exact_duplicate_rows_removed"] == 0
    assert report["cleaning"]["disposition_counts"]["excluded_status"] == 6077
    assert report["seasonality"]["holiday_calendar_joined"] is False
