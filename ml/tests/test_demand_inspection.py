"""Checks for the Amazon sales inspection. No forecast is fit."""

from __future__ import annotations

import pytest

from demand_forecasting.inspect import DEFAULT_CSV, inspect_sales


pytestmark = pytest.mark.skipif(
    not DEFAULT_CSV.is_file(),
    reason="Amazon.csv is not in the local kagglehub cache",
)


def test_the_sales_file_matches_the_inspection_counts() -> None:
    report = inspect_sales(DEFAULT_CSV)
    assert report["records"] == 100000
    assert report["file_bytes"] == 17377579
    assert report["duplicate_rows"] == 0
    assert report["missing_values"]["Quantity"] == 0
    dates = report["dates"]
    assert dates["min"] == "2020-01-01"
    assert dates["max"] == "2024-12-29"
    assert dates["unique_dates"] == 1825
    assert dates["missing_calendar_days"] == 0
    assert dates["invalid_dates"] == 0
    quantity = report["quantity"]
    assert quantity["negative_quantities"] == 0
    assert quantity["invalid_quantities"] == 0
    assert quantity["value_counts"] == {
        "1": 19943,
        "2": 20014,
        "3": 19995,
        "4": 20056,
        "5": 19992,
    }
    identifiers = report["identifiers"]
    assert identifiers["unique_ProductID"] == 50
    assert identifiers["unique_Category"] == 6
    assert identifiers["categories_per_product"]["min"] == 6.0
    assert identifiers["brands_per_product"]["min"] == 10.0
    assert identifiers["unique_SellerID"] == 1999
    geography = report["geography"]
    assert geography["rows_by_country"]["United States"] == 70058
    assert geography["countries_per_city"]["min"] == 5.0
    assert report["amount_identity"]["rows_within_0_02"]["discounted_plus_tax_plus_shipping"] == 100000
    assert report["fields_present"]["lead_time"] is False
    assert report["fields_present"]["current_stock"] is False
    assert report["coverage"]["market_daily_autocorrelation"]["7"] == 0.002169
