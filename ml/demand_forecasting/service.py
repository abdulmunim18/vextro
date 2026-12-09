"""Turn one product's demand into a forecast and an inventory recommendation.

``forecast_method="auto"`` (what the SME screens use) chooses a method on the
product's own past sales with ``demand_forecasting.engine`` and sizes safety
stock from that method's past errors. ``historical_mean`` and the saved SARIMA
remain for the method-proof sample; the saved SARIMA is loaded only for a
synthetic product id that has a model file, never for another product's sales.
"""

from __future__ import annotations

import json
import math
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Mapping, Sequence

import pandas as pd

from demand_forecasting.contracts import (
    SmartInventoryResponse,
    WeekdayMean,
)
from demand_forecasting.engine import ENGINE_VERSION, forecast_demand, load_policy
from demand_forecasting.forecast import FORECAST_DIR, forecast_saved_model
from demand_forecasting.inventory import (
    ASSUMPTIONS,
    calculate_inventory,
    demand_statistics,
    expected_demand,
)
from demand_forecasting.prepare import PREPARED_DIR
from shared.model_cache import cached, file_stamp

PANEL_CSV = PREPARED_DIR / "daily_demand.csv"
EVALUATION_JSON = FORECAST_DIR / "evaluation.json"
CONFIGURATION_JSON = FORECAST_DIR / "model_configuration.json"
MODEL_DIR = FORECAST_DIR / "models"
SAMPLES_DIR = Path(__file__).resolve().parent / "samples"
PERIODS = {7: "next_7_days", 14: "next_14_days", 30: "next_30_days"}
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
PRODUCT_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
CONFIDENCE_CALCULATION = (
    "confidence = round(clip(1 - method_MAE / naive_MAE, 0, 1), 6). "
    "method_MAE and naive_MAE are the chronological test mean absolute errors "
    "at the requested horizon, read from evaluation.json. "
    "method_MAE is the historical mean when that method produces expected_units, "
    "and the selected SARIMA when the saved model produces expected_units. "
    "naive_MAE is the last-value forecast on the same product-days. "
    "sMAPE is not used: on this series a zero-demand day with a forecast near the mean "
    "contributes about 200 to sMAPE, so the percentage does not measure the unit error. "
    "The score is that saved comparison. It is not a probability, not a fill rate, "
    "and it is not recalculated from the sales in the request."
)
ENGINE_CONFIDENCE_CALCULATION = (
    "confidence = round(clip(1 - method_MAE / naive_MAE, 0, 1), 6). Both are daily "
    "mean absolute errors on this product's own past windows, each forecast from the "
    "days before it (when a method is chosen per product, only the windows not used "
    "to choose it); naive_MAE is the same weekday last week. With too little history "
    "to evaluate, confidence is 0. It is not a probability."
)
SERIES_LABELS = {
    "sales": "request_sales",
    "daily": "request_daily_demand",
    "panel": "prepared_synthetic_panel",
    "records": "sales_records",
}


class InventoryServiceError(ValueError):
    """The request cannot be turned into an inventory recommendation."""


def skill_confidence(method_mae: float, naive_mae: float) -> float:
    """Skill of one method against the last-value forecast, clipped to 0–1."""

    if method_mae < 0 or naive_mae < 0:
        raise InventoryServiceError("A test MAE cannot be negative.")
    if naive_mae == 0:
        return 0.0 if method_mae > 0 else 1.0
    skill = 1.0 - (method_mae / naive_mae)
    return round(min(1.0, max(0.0, skill)), 6)


def load_demand_model(artifact_dir: Path | None = None) -> dict[str, object]:
    """Load the saved configuration and the test errors used for confidence."""

    directory = artifact_dir or FORECAST_DIR
    config_path = directory / "model_configuration.json"
    evaluation_path = directory / "evaluation.json"
    stamps = (file_stamp(config_path), file_stamp(evaluation_path))
    if stamps[0] is None or stamps[1] is None:
        loaded = _load_demand_model(directory)
    else:
        loaded = cached(("demand-config", stamps), lambda: _load_demand_model(directory))
    if not isinstance(loaded, dict):
        raise InventoryServiceError("The saved demand configuration could not be read.")
    return dict(loaded)


def _load_demand_model(directory: Path) -> dict[str, object]:
    """Read the demand configuration. The public loader keeps the result."""

    configuration = _read_json(directory / "model_configuration.json")
    evaluation = _read_json(directory / "evaluation.json")
    version = str(configuration.get("model_version", ""))
    if version != "demand-sarima-v1":
        raise InventoryServiceError(
            "The saved configuration is not model_version demand-sarima-v1."
        )
    selected = configuration.get("selected_sarima", {})
    selected_name = str(selected.get("name", ""))
    recommended = str(evaluation.get("selection", {}).get("recommended_model", ""))
    if not selected_name or selected_name != recommended:
        raise InventoryServiceError(
            "The saved SARIMA name in the configuration does not match the evaluation."
        )
    return {
        "model_version": version,
        "selected_model_name": selected_name,
        "dataset_label": str(evaluation.get("dataset_label", "")),
        "evaluation": evaluation,
        "model_dir": directory / "models",
    }


def advise_inventory(
    business_product_id: int,
    *,
    sales: Sequence[Mapping[str, object]] | None = None,
    daily_demand: Sequence[Mapping[str, object]] | None = None,
    trained_product_id: str | None = None,
    current_stock: float | None = None,
    lead_time_days: float | None = None,
    service_level: float = 0.95,
    planning_days: int = 7,
    on_order: float = 0.0,
    horizon_days: int = 30,
    forecast_method: str = "historical_mean",
    gap_policy: str = "zero_inside_own_window",
    demand_series_label: str | None = None,
    stock_source: str = "request",
    stored_reorder_level: int | None = None,
    is_active: bool | None = None,
    artifact_dir: Path | None = None,
    panel_csv: Path | None = None,
    as_of: date | None = None,
) -> dict[str, object]:
    """Forecast demand and calculate stock for one business-product id.

    The id is the caller's id. This function does not look it up. A trained
    product id uses that synthetic series and does not replace the caller's id
    with a database row. With ``auto``, ``as_of`` is today: the forecast starts
    on the day after it, even if the newest sale is older.
    """

    if isinstance(business_product_id, bool) or not isinstance(business_product_id, int):
        raise InventoryServiceError("business_product_id must be a positive integer.")
    if business_product_id < 1:
        raise InventoryServiceError("business_product_id must be a positive integer.")
    if horizon_days not in PERIODS:
        raise InventoryServiceError("horizon_days must be 7, 14, or 30.")
    if forecast_method not in {"auto", "historical_mean", "saved_sarima"}:
        raise InventoryServiceError("forecast_method must be auto, historical_mean or saved_sarima.")
    if gap_policy not in {"zero_inside_own_window", "observed_days_only"}:
        raise InventoryServiceError(
            "gap_policy must be zero_inside_own_window or observed_days_only."
        )
    if isinstance(planning_days, bool) or not isinstance(planning_days, int) or planning_days < 0:
        raise InventoryServiceError("planning_days must be a whole number of zero or more.")
    if planning_days > 90:
        raise InventoryServiceError("planning_days must be 90 or less.")
    stock = _number(current_stock, "current_stock")
    lead = _number(lead_time_days, "lead_time_days")
    if lead > 365:
        raise InventoryServiceError("lead_time_days must be 365 or less.")
    ordered = _number(on_order, "on_order")
    if stock_source not in {"request", "business_products.stock_level"}:
        raise InventoryServiceError("stock_source is not recognized.")
    if stored_reorder_level is not None and (
        isinstance(stored_reorder_level, bool)
        or not isinstance(stored_reorder_level, int)
        or stored_reorder_level < 0
    ):
        raise InventoryServiceError("stored_reorder_level must be a whole number of zero or more.")

    engine_requested = forecast_method == "auto"
    # The engine needs consecutive days to place weekdays and calendar events.
    use_engine = engine_requested and gap_policy == "zero_inside_own_window"
    if engine_requested and not use_engine:
        forecast_method = "historical_mean"
    model = None if use_engine else load_demand_model(artifact_dir)
    trained = _clean_product_id(trained_product_id) if trained_product_id is not None else None
    if engine_requested and trained is not None:
        raise InventoryServiceError("auto forecasts a product's own sales, not a saved series.")
    if trained is not None and (sales is not None or daily_demand is not None):
        raise InventoryServiceError(
            "The saved series is not applied to another product's sales. Provide one demand source."
        )
    sources = sum(
        (
            sales is not None,
            daily_demand is not None,
            trained is not None,
        )
    )
    if sources != 1:
        raise InventoryServiceError(
            "Provide sales, a daily demand series, or a trained_product_id."
        )
    if forecast_method == "saved_sarima" and trained is None:
        raise InventoryServiceError(
            "The saved SARIMA forecast is available for a trained_product_id only. "
            "It is not applied to another product's sales."
        )

    forecast: list[float] | None = None
    product_model_loaded = False
    lead_note = "Supplier lead time is supplied on the request. business_products has stock_level and a stored reorder_level, and it has no lead-time column. This calculation does not write reorder_level."
    cost_note = "No order cost or holding cost is available, so the recommended order quantity is the gap from inventory position up to the target stock. It is not an economic order quantity and it is not the reorder point."
    if use_engine:
        policy = load_policy()
        limitations = [
            lead_note,
            cost_note,
            "Recorded sales are not demand on days the product was out of stock; there is no daily stock history.",
            "Ramadan, Eid, holidays, weather and market prices are not part of this forecast: holiday calendar effects did not improve forecasts in tests, and there is no Pakistani sales history to measure Ramadan or Eid."
            if policy["margin"] >= 1
            else "Ramadan and Eid dates are approximate. Calendar events are used only when they lowered this product's past error. Weather and market prices are not used.",
        ]
    else:
        limitations = [
            "Confidence is the forecasting method's skill against the last-value naive forecast on the synthetic 50-product test. It is not a probability and it is not a holdout of this business product.",
            lead_note,
            cost_note,
            "No holiday calendar is joined. Weekday means are descriptive and are not regressors.",
            "The saved SARIMA is not refit on this request.",
        ]
    if trained is not None:
        if gap_policy != "zero_inside_own_window":
            raise InventoryServiceError(
                "A trained product uses its prepared panel. gap_policy does not apply to that series."
            )
        prepared = _load_prepared_product(trained, panel_csv or PANEL_CSV)
        forecast = _load_saved_forecast(trained, horizon_days, Path(str(model["model_dir"])))
        product_model_loaded = True
        series = prepared["series"]
        preprocessing = prepared["preprocessing"]
        label = _series_label(demand_series_label, "prepared_synthetic_panel", ())
        limitations.append(
            "The demand series is the prepared synthetic rohiteng panel for "
            f"{trained}. business_product_id {business_product_id} is the id on the request. "
            "It was not read from PostgreSQL, and this series is not a VEXTRO stock position."
        )
    elif sales is not None:
        prepared_rows = _prepare_rows(sales, "quantity", gap_policy, allow_zero=False)
        series = prepared_rows["series"]
        preprocessing = prepared_rows["preprocessing"]
        label = _series_label(demand_series_label, "request_sales", ("sales_records",))
        limitations.append(
            "Accepted sale quantities are summed by date. A day with no sale inside the first-to-last window follows gap_policy. sales_records has no order status and no operating calendar."
        )
    else:
        prepared_rows = _prepare_rows(
            daily_demand or [],
            "daily_demand",
            gap_policy,
            allow_zero=True,
        )
        series = prepared_rows["series"]
        preprocessing = prepared_rows["preprocessing"]
        label = _series_label(demand_series_label, "request_daily_demand", ())
        limitations.append(
            "The daily series was supplied directly. Zero values are kept. They are not invented beyond the requested gap policy."
        )
    if label == "sales_records":
        limitations.append(
            "Every accepted sales_records row for this product is included. Rows an earlier import already saved are skipped when a file is imported."
        )
    if trained is None:
        longest, warnings = _data_quality(series, as_of)
        preprocessing = {**preprocessing, "longest_run_without_sales": longest, "warnings": warnings}

    values = [float(item[1]) for item in series]
    try:
        stats = demand_statistics(values)
    except ValueError as error:
        raise InventoryServiceError(str(error)) from error
    average = stats["average_daily_demand"]
    deviation = stats["std_daily_demand"]
    if average is None or deviation is None:
        raise InventoryServiceError(
            "At least two daily observations are required to estimate demand variability."
        )
    daily_forecast: list[float] = []
    forecast_start: date | None = None
    backtest: dict[str, object] | None = None
    demand_spread = float(deviation)
    if use_engine:
        end = series[-1][0]
        gap = 0 if as_of is None else max(0, min((as_of - end).days, 365))
        needed = max(horizon_days, math.ceil(lead + planning_days), 1)
        result = forecast_demand(values, series[0][0], horizon_days, forecast_days=gap + needed)
        forecast = [float(item) for item in result.daily[gap : gap + needed]]
        daily_forecast = [_places(item) for item in forecast[:horizon_days]]
        forecast_start = end + timedelta(days=gap + 1)
        if result.error_spread is not None:
            demand_spread = result.error_spread
        if result.test_windows:
            backtest = {
                "method": result.method,
                "horizon_days": horizon_days,
                "validation_windows": result.validation_windows,
                "test_windows": result.test_windows,
                "metrics": result.test_metrics,
            }
        limitations.append(result.reason)

    inventory_method = "forecast" if forecast_method == "saved_sarima" or use_engine else "average"
    try:
        calculation = calculate_inventory(
            average_daily_demand=float(average),
            std_daily_demand=demand_spread,
            forecast=forecast,
            current_stock=stock,
            lead_time_days=lead,
            service_level=service_level,
            planning_days=planning_days,
            on_order=ordered,
            method=inventory_method,
        )
    except ValueError as error:
        raise InventoryServiceError(str(error)) from error
    if calculation["alert"] == "unknown" or calculation["reorder_point"] is None:
        missing = ", ".join(str(item) for item in calculation["missing_fields"])
        raise InventoryServiceError(f"The inventory calculation is missing {missing}.")

    if use_engine:
        method_name = result.method
        chosen = result.test_metrics.get(result.method)
        naive = result.test_metrics.get("last_week")
        confidence_inputs = None
        confidence = 0.0
        confidence_scope = "not_evaluated"
        if chosen and naive:
            confidence = skill_confidence(chosen["mae"], naive["mae"])
            confidence_scope = "product_backtest"
            confidence_inputs = {
                "horizon_days": horizon_days,
                "method_name": method_name,
                "method_mae": chosen["mae"],
                "naive_mae": naive["mae"],
            }
        expected_units = sum(forecast[:horizon_days])
        saved_units = None
        model_version, selected_model_name = ENGINE_VERSION, method_name
        confidence_calculation = ENGINE_CONFIDENCE_CALCULATION
        filled = 0.0
    else:
        method_name = (
            str(model["selected_model_name"])
            if forecast_method == "saved_sarima"
            else "historical_mean"
        )
        evaluation = model["evaluation"]
        assert isinstance(evaluation, dict)
        method_mae = _mae(evaluation, method_name, horizon_days)
        naive_mae = _mae(evaluation, "naive", horizon_days)
        confidence = skill_confidence(method_mae, naive_mae)
        confidence_scope = "method_proof_test_window"
        confidence_inputs = {
            "horizon_days": horizon_days,
            "method_name": method_name,
            "method_mae": method_mae,
            "naive_mae": naive_mae,
        }
        horizon_demand = expected_demand(horizon_days, float(average), forecast)
        if forecast_method == "saved_sarima":
            expected_units = horizon_demand["from_forecast"]
        else:
            expected_units = horizon_demand["from_average"]
        if expected_units is None:
            raise InventoryServiceError("The forecast period has no expected demand.")
        saved_units = None if horizon_demand["from_forecast"] is None else float(horizon_demand["from_forecast"])
        # Without the saved model, the numbers come from this series' average.
        model_version = str(model["model_version"]) if product_model_loaded else ENGINE_VERSION
        selected_model_name = str(model["selected_model_name"]) if product_model_loaded else method_name
        confidence_calculation = CONFIDENCE_CALCULATION
        filled = 0.0 if forecast is None else horizon_demand["days_filled_by_average"]
    seasonality = _seasonality(series)
    if backtest is not None and backtest["method"] == "calendar":
        seasonality = {
            **seasonality,
            "holiday_calendar_joined": True,
            "note": "The forecast uses Pakistan's calendar (Ramadan, Eid, national holidays) because it lowered this product's past error.",
        }
    assumptions = list(ASSUMPTIONS)
    if use_engine:
        measured = (
            "how far the forecast's past 7-day totals were from the units sold, expressed per day"
            if policy["safety_rule"] == "weekly"
            else "the root mean square of the forecast's past daily errors"
        )
        replaced = {
            "Demand variability": f"Safety stock uses {measured}; without a past evaluation, the standard deviation of daily demand.",
        }
        if policy["safety_rule"] == "weekly":
            replaced["Daily demands are treated as independent"] = "Forecast errors of different weeks are treated as independent."
        assumptions = [
            next((text for start, text in replaced.items() if item.startswith(start)), item)
            for item in assumptions
        ]
    assumptions.append(
        "Expected units cover the forecast horizon. The reorder point covers the supplier lead time. "
        "Recommended stock covers the lead time plus the planning period, which is the review interval."
    )
    payload = {
        "business_product_id": business_product_id,
        "forecast_period": PERIODS[horizon_days],
        "expected_units": _places(expected_units),
        "reorder_point": _places(calculation["reorder_point"]),
        "confidence": confidence,
        "current_stock": _places(stock),
        "lead_time_days": _places(lead),
        "safety_stock": _places(calculation["safety_stock"]),
        "recommended_stock": _places(calculation["target_stock"]),
        "recommended_order_quantity": _places(calculation["suggested_order_quantity"]),
        "stock_status": calculation["alert"],
        "low_stock": calculation["alert"] == "below_reorder_point",
        "model_version": model_version,
        "forecast_method": forecast_method,
        "confidence_calculation": confidence_calculation,
        "confidence_scope": confidence_scope,
        "confidence_inputs": confidence_inputs,
        "demand_series_id": trained,
        "demand_series_label": label,
        "stock_source": stock_source,
        "lead_time_source": "request",
        "service_level": service_level,
        "z_score": _places(calculation["z_score"]),
        "planning_days": planning_days,
        "on_order": _places(ordered),
        "inventory_position": _places(calculation["inventory_position"]),
        "average_daily_demand": _places(average),
        "std_daily_demand": _places(deviation),
        "expected_demand_during_lead_time": _places(calculation["expected_demand_during_lead_time"]),
        "reorder_point_average": _places(calculation["reorder_point_average"]),
        "reorder_point_forecast": (
            None
            if calculation["reorder_point_forecast"] is None
            else _places(calculation["reorder_point_forecast"])
        ),
        "saved_model_expected_units": None if saved_units is None else _places(saved_units),
        "selected_model_name": selected_model_name,
        "product_model_loaded": product_model_loaded,
        "stored_reorder_level": stored_reorder_level,
        "is_active": is_active,
        "preprocessing": preprocessing,
        "seasonality": seasonality,
        "forecast_days_filled_by_average": _places(filled),
        "daily_forecast": daily_forecast,
        "forecast_start": forecast_start,
        "backtest": backtest,
        "assumptions": assumptions,
        "limitations": limitations,
    }
    validated = SmartInventoryResponse.model_validate(payload)
    return validated.model_dump(mode="json")


def write_method_proof_sample(destination: Path | None = None) -> dict[str, object]:
    """Write the sample request and the response produced from the saved series."""

    directory = destination or SAMPLES_DIR
    directory.mkdir(parents=True, exist_ok=True)
    request = {
        "business_product_id": 101,
        "trained_product_id": "P00001",
        "current_stock": 8,
        "lead_time_days": 7,
        "service_level": 0.95,
        "planning_days": 7,
        "on_order": 0,
        "horizon_days": 30,
        "forecast_method": "historical_mean",
    }
    response = advise_inventory(**request)
    (directory / "inventory_request.json").write_text(
        json.dumps(request, indent=2) + "\n",
        encoding="utf-8",
    )
    (directory / "inventory_response.json").write_text(
        json.dumps(response, indent=2) + "\n",
        encoding="utf-8",
    )
    return response


def _prepare_rows(
    rows: Sequence[Mapping[str, object]],
    quantity_field: str,
    gap_policy: str,
    *,
    allow_zero: bool,
) -> dict[str, object]:
    if not rows:
        raise InventoryServiceError("At least two daily observations are required.")
    totals: dict[date, int] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            raise InventoryServiceError("Each demand row must contain a date and a quantity.")
        day = _as_date(row.get("sale_date", row.get("date")))
        quantity = _whole_quantity(row.get(quantity_field), allow_zero=allow_zero)
        totals[day] = totals.get(day, 0) + quantity
    if not totals:
        raise InventoryServiceError("At least two daily observations are required.")
    ordered = sorted(totals)
    series: list[tuple[date, int]] = []
    if gap_policy == "observed_days_only":
        series = [(day, totals[day]) for day in ordered]
    else:
        cursor = ordered[0]
        while cursor <= ordered[-1]:
            series.append((cursor, totals.get(cursor, 0)))
            cursor += timedelta(days=1)
    if len(series) < 2:
        raise InventoryServiceError(
            "At least two daily observations are required to estimate demand variability."
        )
    counts: dict[str, int] = defaultdict(int)
    present = set(ordered)
    for day, quantity in series:
        if day not in present:
            counts["zero_inside_own_window"] += 1
        elif quantity > 0:
            counts["observed"] += 1
        else:
            counts["supplied_zero"] += 1
    observed_days = counts.get("observed", 0)
    preprocessing = {
        "input_rows": len(rows),
        "history_start": series[0][0],
        "history_end": series[-1][0],
        "history_days": len(series),
        "observed_days": observed_days,
        "zero_days": len(series) - observed_days,
        "quantity_sum": int(sum(quantity for _, quantity in series)),
        "gap_policy": gap_policy,
        "demand_source_counts": dict(counts),
    }
    return {"series": series, "preprocessing": preprocessing}


def _data_quality(series: Sequence[tuple[date, int]], as_of: date | None) -> tuple[int, list[str]]:
    """The longest run of days without a sale, and what that may mean."""

    longest, current, run_end = 0, 0, series[0][0]
    for day, quantity in series:
        current = current + 1 if quantity == 0 else 0
        if current > longest:
            longest, run_end = current, day
    selling = sum(1 for _day, quantity in series if quantity > 0)
    warnings: list[str] = []
    if longest >= max(14, 4 * len(series) / max(selling, 1)):
        start = run_end - timedelta(days=longest - 1)
        warnings.append(
            f"No sales for {longest} days in a row ({start.isoformat()} to {run_end.isoformat()}). "
            "Check that no sales file is missing."
        )
    if as_of is not None and (as_of - series[-1][0]).days > 14:
        warnings.append(
            f"The newest recorded sale is {(as_of - series[-1][0]).days} days old. Import recent sales for a current forecast."
        )
    if len(series) < 56:
        warnings.append("There is less than 8 weeks of history, so the forecast is rough.")
    return longest, warnings


def _load_prepared_product(product_id: str, panel_csv: Path) -> dict[str, object]:
    if not panel_csv.is_file():
        raise InventoryServiceError(f"The prepared demand panel was not found at {panel_csv}.")
    frame = pd.read_csv(
        panel_csv,
        usecols=["product_id", "date", "daily_demand", "demand_source"],
    )
    product = frame.loc[frame["product_id"].astype(str).eq(product_id)].copy()
    if product.empty:
        raise InventoryServiceError(f"No prepared series exists for {product_id}.")
    product["date"] = pd.to_datetime(product["date"])
    product["daily_demand"] = pd.to_numeric(product["daily_demand"])
    if product["daily_demand"].isna().any() or product["date"].isna().any():
        raise InventoryServiceError(f"The prepared series for {product_id} has a missing value.")
    if (product["daily_demand"] < 0).any() or (product["daily_demand"] % 1 != 0).any():
        raise InventoryServiceError(f"The prepared series for {product_id} has an invalid demand value.")
    if product["date"].duplicated().any():
        raise InventoryServiceError(f"The prepared series for {product_id} repeats a date.")
    product = product.sort_values("date", kind="mergesort")
    series = [
        (value.date(), int(demand))
        for value, demand in zip(product["date"], product["daily_demand"], strict=True)
    ]
    if len(series) < 2:
        raise InventoryServiceError(f"The prepared series for {product_id} has fewer than two days.")
    counts = {str(name): int(count) for name, count in product["demand_source"].value_counts().items()}
    observed_days = int(product["demand_source"].eq("observed").sum())
    preprocessing = {
        "input_rows": int(len(product)),
        "history_start": series[0][0],
        "history_end": series[-1][0],
        "history_days": len(series),
        "observed_days": observed_days,
        "zero_days": len(series) - observed_days,
        "quantity_sum": int(product["daily_demand"].sum()),
        "gap_policy": "prepared_panel",
        "demand_source_counts": counts,
    }
    return {"series": series, "preprocessing": preprocessing}


def _load_saved_forecast(product_id: str, horizon: int, model_dir: Path) -> list[float]:
    path = model_dir / f"{product_id}.pkl"
    stamp = file_stamp(path)
    if stamp is None:
        raise InventoryServiceError(f"No saved demand model exists for {product_id}.")
    stored = cached(("demand-forward", stamp), lambda: _forward_forecast(path))
    if not isinstance(stored, list):
        raise InventoryServiceError("The saved demand forecast could not be read.")
    if horizon > len(stored):
        raise InventoryServiceError("The saved model did not return the requested horizon.")
    return [float(item) for item in stored[:horizon]]


def _forward_forecast(path: Path) -> list[float]:
    forecast = forecast_saved_model(path, 30)
    values = [float(item) for item in forecast["forecast"].tolist()]
    if len(values) != 30:
        raise InventoryServiceError("The saved model did not return 30 forecast days.")
    if any(item < 0 for item in values):
        raise InventoryServiceError("The saved forecast contains a negative value after clipping.")
    return values


def _seasonality(series: Sequence[tuple[date, int]]) -> dict[str, object]:
    if len(series) < 14:
        return {
            "available": False,
            "weekday_means": [],
            "weekday_range": None,
            "holiday_calendar_joined": False,
            "note": "Weekday means are reported from 14 daily observations upward. No holiday calendar is joined.",
        }
    grouped: dict[int, list[int]] = defaultdict(list)
    for day, quantity in series:
        grouped[day.weekday()].append(quantity)
    means = []
    for index, name in enumerate(WEEKDAYS):
        if index not in grouped:
            continue
        values = grouped[index]
        means.append(
            WeekdayMean(
                weekday=name,
                mean_demand=_places(sum(values) / len(values)),
            ).model_dump()
        )
    numbers = [float(item["mean_demand"]) for item in means]
    return {
        "available": True,
        "weekday_means": means,
        "weekday_range": _places(max(numbers) - min(numbers)),
        "holiday_calendar_joined": False,
        "note": "Weekday means use this daily series, including zero-demand days that the series contains. No holiday calendar is joined, and these means are not model regressors.",
    }


def _mae(evaluation: dict[str, object], name: str, horizon: int) -> float:
    models = evaluation.get("test", {})
    if not isinstance(models, dict):
        raise InventoryServiceError("The evaluation has no test section.")
    rows = models.get("models", [])
    if not isinstance(rows, list):
        raise InventoryServiceError("The evaluation has no test models.")
    for row in rows:
        if isinstance(row, dict) and row.get("name") == name:
            by_horizon = row.get("by_horizon", {})
            if isinstance(by_horizon, dict) and str(horizon) in by_horizon:
                bucket = by_horizon[str(horizon)]
                if isinstance(bucket, dict) and "mae" in bucket:
                    return float(bucket["mae"])
    raise InventoryServiceError(f"The evaluation has no {name} MAE at {horizon} days.")


def _series_label(requested: str | None, default: str, also_allowed: tuple[str, ...]) -> str:
    if requested is None:
        return default
    if requested == default or requested in also_allowed:
        return requested
    raise InventoryServiceError("demand_series_label does not match the demand source.")


def _clean_product_id(product_id: str) -> str:
    cleaned = product_id.strip()
    if PRODUCT_ID_PATTERN.fullmatch(cleaned) is None:
        raise InventoryServiceError("trained_product_id contains unsupported characters.")
    return cleaned


def _as_date(value: object) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return date.fromisoformat(value.strip()[:10])
        except ValueError as error:
            raise InventoryServiceError(f"Invalid demand date: {value}.") from error
    raise InventoryServiceError("Each demand row needs a sale date.")


def _whole_quantity(value: object, *, allow_zero: bool) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InventoryServiceError("Demand quantity must be a whole number.")
    if isinstance(value, float) and not value.is_integer():
        raise InventoryServiceError("Demand quantity must be a whole number.")
    quantity = int(value)
    if quantity < 0 or (quantity == 0 and not allow_zero):
        raise InventoryServiceError("A sale quantity must be greater than zero.")
    return quantity


def _number(value: object, name: str) -> float:
    if value is None:
        raise InventoryServiceError(f"{name} is required. It is not filled in when it is missing.")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InventoryServiceError(f"{name} must be a number.")
    number = float(value)
    if number != number or number < 0:
        raise InventoryServiceError(f"{name} must be zero or greater.")
    return number


def _places(value: object) -> float:
    return round(float(value), 6)


def _read_json(path: Path) -> dict[str, object]:
    if not path.is_file():
        raise InventoryServiceError(f"The demand artifact was not found at {path}.")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise InventoryServiceError(f"The demand artifact at {path} is not valid JSON.") from error
    if not isinstance(payload, dict):
        raise InventoryServiceError(f"The demand artifact at {path} is not an object.")
    return payload


if __name__ == "__main__":
    result = write_method_proof_sample()
    print(result["business_product_id"])
    print(result["forecast_period"])
    print(result["expected_units"])
    print(result["reorder_point"])
    print(result["confidence"])
    print(result["stock_status"])
    print(result["recommended_order_quantity"])
