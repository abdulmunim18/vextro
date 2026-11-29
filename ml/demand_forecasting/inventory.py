"""Turn daily demand into a reorder point, safety stock, and an order quantity.

Current stock and supplier lead time are inputs. This module does not invent
them and does not read or write the VEXTRO database.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
from pathlib import Path
from typing import Sequence

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from demand_forecasting.inspect import DEFAULT_CSV
from demand_forecasting.prepare import FIGURE_DIR, PREPARED_DIR

FORECAST_DIR = PREPARED_DIR.parent / "forecast"
INVENTORY_DIR = PREPARED_DIR.parent / "inventory"
PANEL_CSV = PREPARED_DIR / "daily_demand.csv"
FORECAST_CSV = FORECAST_DIR / "forecasts.csv"
EVALUATION_JSON = FORECAST_DIR / "evaluation.json"

ASSUMPTIONS = (
    "Daily demands are treated as independent.",
    "Supplier lead time is constant. The formula has no lead-time variability because no lead-time history is available.",
    "Demand variability is the sample standard deviation of daily demand, including zero-sales days.",
    "The Z-score is the standard-normal quantile of the cycle service level: the probability of no stockout during the protection period. It is not a fill rate.",
    "Safety stock on the reorder point uses the supplier lead time. Safety stock on the order-up-to target uses the lead time plus the planning period.",
    "The planning period is the review interval, in days. The target covers that interval plus the lead time, because a replenishment ordered now arrives after the lead time and the next review is one planning period later.",
    "Inventory position is current stock plus the supplied on-order quantity. No backorder field is available.",
    "No order cost or holding cost is available, so the suggested quantity is the gap up to the target stock. It is not an economic order quantity, and it is not the reorder point.",
    "Current stock, lead time, service level, planning period, and on-order quantity are supplied assumptions when the sales file does not contain them.",
)


def z_score(service_level: float) -> float:
    """Return the standard-normal quantile for a cycle service level."""

    if not 0 < service_level < 1:
        raise ValueError("The service level must be between 0 and 1.")
    return float(statistics.NormalDist().inv_cdf(service_level))


def safety_stock(daily_std: float, protection_days: float, service_level: float) -> float:
    """Return Z * daily standard deviation * sqrt(protection time)."""

    _require_non_negative(daily_std, "daily standard deviation")
    _require_non_negative(protection_days, "protection time")
    return z_score(service_level) * daily_std * math.sqrt(protection_days)


def demand_statistics(daily_demand: Sequence[float]) -> dict[str, float | int | None]:
    """Average and sample standard deviation of a daily demand series."""

    values = [float(value) for value in daily_demand]
    if any(value < 0 for value in values):
        raise ValueError("Daily demand cannot be negative.")
    count = len(values)
    if count == 0:
        return {"count": 0, "average_daily_demand": None, "std_daily_demand": None, "std_definition": "sample"}
    average = float(sum(values) / count)
    deviation = None if count < 2 else float(statistics.stdev(values))
    return {
        "count": count,
        "average_daily_demand": average,
        "std_daily_demand": deviation,
        "std_definition": "sample, divisor n-1",
    }


def expected_demand(
    days: float,
    average_daily_demand: float,
    forecast: Sequence[float] | None = None,
) -> dict[str, float | int]:
    """Expected units over a horizon.

    Whole forecast days are added first. A fractional day uses that fraction of
    the next forecast day. Days past the end of the forecast use the average.
    """

    _require_non_negative(days, "days")
    _require_non_negative(average_daily_demand, "average daily demand")
    path = [] if forecast is None else [float(value) for value in forecast]
    if any(value < 0 for value in path):
        raise ValueError("Forecast demand cannot be negative.")
    whole = int(math.floor(days))
    fraction = days - whole
    total = 0.0
    days_filled_by_average = 0.0
    for index in range(whole):
        if index < len(path):
            total += path[index]
        else:
            total += average_daily_demand
            days_filled_by_average += 1
    if fraction:
        if whole < len(path):
            total += fraction * path[whole]
        else:
            total += fraction * average_daily_demand
            days_filled_by_average += fraction
    return {
        "days": float(days),
        "from_average": float(average_daily_demand * days),
        "from_forecast": None if forecast is None else float(total),
        "forecast_days_available": len(path),
        "days_filled_by_average": float(days_filled_by_average),
    }


def stock_alert(current_stock: float, reorder_point: float, tolerance: float = 1e-6) -> str:
    """Classify stock against the reorder point."""

    _require_non_negative(current_stock, "current stock")
    _require_non_negative(tolerance, "tolerance")
    if math.isclose(current_stock, reorder_point, rel_tol=0.0, abs_tol=tolerance):
        return "at_reorder_point"
    if current_stock < reorder_point:
        return "below_reorder_point"
    return "above_reorder_point"


def calculate_inventory(
    *,
    average_daily_demand: float | None,
    std_daily_demand: float | None,
    forecast: Sequence[float] | None = None,
    current_stock: float | None,
    lead_time_days: float | None,
    service_level: float = 0.95,
    planning_days: float = 0.0,
    on_order: float = 0.0,
    method: str = "average",
    tolerance: float = 1e-6,
) -> dict[str, object]:
    """Calculate safety stock, the reorder point, the target, and the order quantity."""

    if method not in {"average", "forecast"}:
        raise ValueError("The demand method must be 'average' or 'forecast'.")
    _require_non_negative(planning_days, "planning period")
    _require_non_negative(on_order, "on-order quantity")
    if current_stock is not None:
        _require_non_negative(current_stock, "current stock")
    if lead_time_days is not None:
        _require_non_negative(lead_time_days, "lead time")
    if average_daily_demand is not None:
        _require_non_negative(average_daily_demand, "average daily demand")
    if std_daily_demand is not None:
        _require_non_negative(std_daily_demand, "daily standard deviation")
    score = z_score(service_level)
    missing = _missing_fields(
        average_daily_demand,
        std_daily_demand,
        forecast,
        current_stock,
        lead_time_days,
        method,
    )
    result: dict[str, object] = {
        "method": method,
        "service_level": service_level,
        "z_score": score,
        "planning_days": planning_days,
        "lead_time_days": lead_time_days,
        "protection_days": None,
        "current_stock": current_stock,
        "on_order": on_order,
        "inventory_position": None,
        "average_daily_demand": average_daily_demand,
        "std_daily_demand": std_daily_demand,
        "expected_demand_during_lead_time_average": None,
        "expected_demand_during_lead_time_forecast": None,
        "expected_demand_during_lead_time": None,
        "expected_demand_during_planning_period": None,
        "expected_demand_over_protection": None,
        "safety_stock": None,
        "target_safety_stock": None,
        "reorder_point_average": None,
        "reorder_point_forecast": None,
        "reorder_point": None,
        "target_stock": None,
        "suggested_order_quantity": None,
        "alert": "unknown",
        "missing_fields": missing,
        "assumptions": list(ASSUMPTIONS),
    }
    if missing:
        return result
    assert average_daily_demand is not None
    assert std_daily_demand is not None
    assert lead_time_days is not None
    assert current_stock is not None
    lead = expected_demand(lead_time_days, average_daily_demand, forecast)
    protection_days = lead_time_days + planning_days
    protection = expected_demand(protection_days, average_daily_demand, forecast)
    planning = expected_demand(planning_days, average_daily_demand, forecast)
    lead_average = float(lead["from_average"])
    lead_forecast = None if lead["from_forecast"] is None else float(lead["from_forecast"])
    used_lead = float(lead_forecast if method == "forecast" else lead_average)
    used_protection = float(protection["from_forecast"] if method == "forecast" else protection["from_average"])
    used_planning = float(planning["from_forecast"] if method == "forecast" else planning["from_average"])
    reorder_safety = safety_stock(std_daily_demand, lead_time_days, service_level)
    target_safety = safety_stock(std_daily_demand, protection_days, service_level)
    reorder_average = lead_average + reorder_safety
    reorder_forecast = None if lead_forecast is None else lead_forecast + reorder_safety
    reorder = used_lead + reorder_safety
    target = used_protection + target_safety
    position = current_stock + on_order
    result.update(
        {
            "protection_days": protection_days,
            "inventory_position": position,
            "expected_demand_during_lead_time_average": lead_average,
            "expected_demand_during_lead_time_forecast": lead_forecast,
            "expected_demand_during_lead_time": used_lead,
            "expected_demand_during_planning_period": used_planning,
            "expected_demand_over_protection": used_protection,
            "safety_stock": reorder_safety,
            "target_safety_stock": target_safety,
            "reorder_point_average": reorder_average,
            "reorder_point_forecast": reorder_forecast,
            "reorder_point": reorder,
            "target_stock": target,
            "suggested_order_quantity": max(0.0, target - position),
            "alert": stock_alert(current_stock, reorder, tolerance),
            "forecast_days_filled_by_average": None if forecast is None else protection["days_filled_by_average"],
        }
    )
    return result


def field_availability(sales_columns: Sequence[str]) -> dict[str, object]:
    """Compare the calculator inputs with the sales file and the database models."""

    present = set(sales_columns)
    wanted = {
        "product_id": ("ProductID", "product_id"),
        "demand_quantity": ("Quantity", "daily_demand", "quantity"),
        "demand_date": ("OrderDate", "date", "sale_date"),
        "current_stock": ("stock_level", "current_stock", "on_hand"),
        "lead_time": ("lead_time", "supplier_lead_time"),
        "service_level": ("service_level",),
        "supplier": ("supplier", "supplier_id"),
    }
    file_fields = {
        name: sorted(column for column in aliases if column in present)
        for name, aliases in wanted.items()
    }
    return {
        "sales_file_columns": list(sales_columns),
        "sales_file_matches": file_fields,
        "postgresql_queried": False,
        "database_models": {
            "business_products.stock_level": "The column exists on the model. No rows were read.",
            "business_products.reorder_level": "The column exists on the model as a stored threshold. This calculator does not overwrite it, and no rows were read.",
            "business_products.lead_time": "No lead-time column exists on the model.",
            "business_products.service_level": "No service-level column exists on the model.",
            "business_products.supplier": "No supplier column exists on the model.",
            "sales_records.sale_date": "The column exists on the model. No rows were read.",
            "sales_records.quantity": "The column exists on the model. No rows were read.",
            "sales_records.lead_time": "No lead-time column exists on the sales record.",
        },
    }


def run_inventory(
    *,
    product_id: str = "P00001",
    current_stock: float = 8,
    lead_time_days: float = 7,
    service_level: float = 0.95,
    planning_days: float = 7,
    on_order: float = 0,
    panel_path: Path = PANEL_CSV,
    forecast_path: Path = FORECAST_CSV,
    evaluation_path: Path = EVALUATION_JSON,
    sales_path: Path = DEFAULT_CSV,
    destination: Path = INVENTORY_DIR,
    figure_dir: Path = FIGURE_DIR,
) -> dict[str, object]:
    """Write the example recommendations, scenarios, and charts."""

    panel = pd.read_csv(panel_path, parse_dates=["date"])
    forecasts = pd.read_csv(forecast_path)
    evaluation = json.loads(evaluation_path.read_text(encoding="utf-8"))
    sales_columns = [str(column) for column in pd.read_csv(sales_path, nrows=0).columns]
    product = _product_inputs(panel, forecasts, product_id)
    method = _method_decision(evaluation)
    report = {
        "dataset_label": "synthetic rohiteng demand series; stock and lead time are example assumptions",
        "field_availability": field_availability(sales_columns),
        "method_decision": method,
        "example_inputs": {
            "current_stock": current_stock,
            "lead_time_days": lead_time_days,
            "service_level": service_level,
            "planning_days": planning_days,
            "on_order": on_order,
            "source": "example_assumption",
        },
        "formula_illustration": _formula_illustration(),
        "product": _product_recommendation(product, current_stock, lead_time_days, service_level, planning_days, on_order, method["method"]),
        "scenarios": _scenarios(product, service_level, method["method"]),
    }
    destination.mkdir(parents=True, exist_ok=True)
    figure_dir.mkdir(parents=True, exist_ok=True)
    figures = _save_figures(product, report, service_level, figure_dir)
    report["artifacts"] = {
        "recommendations": str(destination / "recommendations.json"),
        "scenarios": str(destination / "scenarios.csv"),
        "figures": [str(path) for path in figures],
    }
    (destination / "recommendations.json").write_text(json.dumps(_jsonable(report), indent=2), encoding="utf-8")
    _scenarios_frame(report["scenarios"]).to_csv(destination / "scenarios.csv", index=False)
    return report


def _product_inputs(panel: pd.DataFrame, forecasts: pd.DataFrame, product_id: str) -> dict[str, object]:
    rows = panel.loc[panel["product_id"].eq(product_id)].sort_values("date")
    if rows.empty:
        raise ValueError(f"The demand panel has no rows for {product_id}.")
    forward = forecasts.loc[
        forecasts["product_id"].eq(product_id)
        & forecasts["window"].eq("forward")
        & forecasts["model"].astype(str).str.startswith("sarima_")
    ].sort_values("horizon_day")
    if forward.empty:
        raise ValueError(f"The forecast file has no forward SARIMA path for {product_id}.")
    stats = demand_statistics(rows["daily_demand"].tolist())
    return {
        "product_id": product_id,
        "product_name": str(rows["product_name"].iloc[0]),
        "history_start": str(rows["date"].min().date()),
        "history_end": str(rows["date"].max().date()),
        "statistics": stats,
        "forecast": [float(value) for value in forward["forecast"].tolist()],
        "forecast_model": str(forward["model"].iloc[0]),
        "forecast_origin": str(forward["origin_date"].iloc[0]),
    }


def _method_decision(evaluation: dict[str, object]) -> dict[str, object]:
    models = {str(row["name"]): row for row in evaluation["test"]["models"]}
    selected = str(evaluation["selection"]["selected_sarima"]["name"])
    mean_mae = float(models["historical_mean"]["by_horizon"]["30"]["mae"])
    sarima_mae = float(models[selected]["by_horizon"]["30"]["mae"])
    method = "average" if mean_mae <= sarima_mae else "forecast"
    return {
        "method": method,
        "historical_mean_mae_30": mean_mae,
        "selected_forecast_mae_30": sarima_mae,
        "selected_forecast": selected,
        "reason": (
            "The 30-day test MAE is "
            f"{mean_mae} for the historical mean and {sarima_mae} for {selected}. "
            "The reorder point used for the alert takes lead-time demand from the better of those two. "
            "Both reorder points are retained."
        ),
    }


def _product_recommendation(
    product: dict[str, object],
    current_stock: float,
    lead_time_days: float,
    service_level: float,
    planning_days: float,
    on_order: float,
    method: str,
) -> dict[str, object]:
    stats = product["statistics"]
    calculated = calculate_inventory(
        average_daily_demand=stats["average_daily_demand"],
        std_daily_demand=stats["std_daily_demand"],
        forecast=product["forecast"],
        current_stock=current_stock,
        lead_time_days=lead_time_days,
        service_level=service_level,
        planning_days=planning_days,
        on_order=on_order,
        method=method,
    )
    return {
        "product_id": product["product_id"],
        "product_name": product["product_name"],
        "history_start": product["history_start"],
        "history_end": product["history_end"],
        "history_days": stats["count"],
        "forecast_model": product["forecast_model"],
        "forecast_origin": product["forecast_origin"],
        "input_sources": {
            "average_daily_demand": "measured_daily_series",
            "std_daily_demand": "measured_daily_series",
            "forecast": "saved_forward_forecast",
            "current_stock": "example_assumption",
            "lead_time_days": "example_assumption",
            "service_level": "configured_assumption",
            "planning_days": "configured_assumption",
            "on_order": "configured_assumption",
        },
        "calculation": calculated,
    }


def _formula_illustration() -> dict[str, object]:
    service_level = 0.95
    lead_time = 5.0
    average = 10.0
    target_safety = 15.0
    deviation = target_safety / (z_score(service_level) * math.sqrt(lead_time))
    calculation = calculate_inventory(
        average_daily_demand=average,
        std_daily_demand=deviation,
        current_stock=40,
        lead_time_days=lead_time,
        service_level=service_level,
        planning_days=0,
        method="average",
    )
    return {
        "label": "formula_illustration",
        "input_sources": {
            "average_daily_demand": "worked_example",
            "std_daily_demand": "chosen_so_safety_stock_is_15",
            "current_stock": "worked_example",
            "lead_time_days": "worked_example",
        },
        "narrative": (
            "Average demand is 10 units per day and the lead time is 5 days, so expected demand during the lead time is 50. "
            "The daily standard deviation is chosen so that Z * standard deviation * sqrt(5) equals 15. "
            "The reorder point is 50 + 15 = 65. "
            "Current stock in the example is 40, which is below 65, so the suggested order quantity is 65 - 40 = 25. "
            "The reorder point is the level that triggers the order. The order quantity is the gap from stock to the target."
        ),
        "calculation": calculation,
    }


def _scenarios(product: dict[str, object], service_level: float, method: str) -> list[dict[str, object]]:
    stats = product["statistics"]
    average = stats["average_daily_demand"]
    deviation = stats["std_daily_demand"]
    forecast = product["forecast"]
    rows = [
        _scenario(
            "earbuds_example",
            product,
            average_daily_demand=average,
            std_daily_demand=deviation,
            forecast=forecast,
            current_stock=8,
            lead_time_days=7,
            planning_days=7,
            service_level=service_level,
            method=method,
            stock_source="example_assumption",
            lead_source="example_assumption",
        ),
        _scenario(
            "low_current_stock",
            product,
            average_daily_demand=average,
            std_daily_demand=deviation,
            forecast=forecast,
            current_stock=0,
            lead_time_days=7,
            planning_days=7,
            service_level=service_level,
            method=method,
            stock_source="example_assumption",
            lead_source="example_assumption",
        ),
        _scenario(
            "stock_above_target",
            product,
            average_daily_demand=average,
            std_daily_demand=deviation,
            forecast=forecast,
            current_stock=80,
            lead_time_days=7,
            planning_days=7,
            service_level=service_level,
            method=method,
            stock_source="example_assumption",
            lead_source="example_assumption",
        ),
        _scenario(
            "long_lead_time",
            product,
            average_daily_demand=average,
            std_daily_demand=deviation,
            forecast=forecast,
            current_stock=8,
            lead_time_days=30,
            planning_days=7,
            service_level=service_level,
            method=method,
            stock_source="example_assumption",
            lead_source="example_assumption",
        ),
        _scenario(
            "high_demand",
            None,
            average_daily_demand=20,
            std_daily_demand=4,
            forecast=[20] * 14,
            current_stock=8,
            lead_time_days=7,
            planning_days=7,
            service_level=service_level,
            method="average",
            stock_source="example_assumption",
            lead_source="example_assumption",
        ),
        _scenario(
            "low_demand",
            None,
            average_daily_demand=1,
            std_daily_demand=0.5,
            forecast=[1] * 14,
            current_stock=8,
            lead_time_days=7,
            planning_days=7,
            service_level=service_level,
            method="average",
            stock_source="example_assumption",
            lead_source="example_assumption",
        ),
        _scenario(
            "zero_demand",
            None,
            average_daily_demand=0,
            std_daily_demand=0,
            forecast=[0, 0, 0, 0, 0],
            current_stock=4,
            lead_time_days=5,
            planning_days=0,
            service_level=service_level,
            method="average",
            stock_source="example_assumption",
            lead_source="example_assumption",
        ),
        _scenario(
            "sudden_demand_increase",
            None,
            average_daily_demand=1,
            std_daily_demand=0.2,
            forecast=[10, 10, 10, 10, 10],
            current_stock=8,
            lead_time_days=5,
            planning_days=0,
            service_level=service_level,
            method="forecast",
            stock_source="example_assumption",
            lead_source="example_assumption",
        ),
        _scenario(
            "missing_current_stock",
            product,
            average_daily_demand=average,
            std_daily_demand=deviation,
            forecast=forecast,
            current_stock=None,
            lead_time_days=7,
            planning_days=7,
            service_level=service_level,
            method=method,
            stock_source="missing",
            lead_source="example_assumption",
        ),
        _scenario(
            "missing_lead_time",
            product,
            average_daily_demand=average,
            std_daily_demand=deviation,
            forecast=forecast,
            current_stock=8,
            lead_time_days=None,
            planning_days=7,
            service_level=service_level,
            method=method,
            stock_source="example_assumption",
            lead_source="missing",
        ),
    ]
    return rows


def _scenario(
    name: str,
    product: dict[str, object] | None,
    *,
    average_daily_demand: float | None,
    std_daily_demand: float | None,
    forecast: Sequence[float] | None,
    current_stock: float | None,
    lead_time_days: float | None,
    planning_days: float,
    service_level: float,
    method: str,
    stock_source: str,
    lead_source: str,
) -> dict[str, object]:
    calculation = calculate_inventory(
        average_daily_demand=average_daily_demand,
        std_daily_demand=std_daily_demand,
        forecast=forecast,
        current_stock=current_stock,
        lead_time_days=lead_time_days,
        service_level=service_level,
        planning_days=planning_days,
        method=method,
    )
    return {
        "scenario": name,
        "product_id": None if product is None else product["product_id"],
        "product_name": None if product is None else product["product_name"],
        "stock_source": stock_source,
        "lead_time_source": lead_source,
        "calculation": calculation,
    }


def _save_figures(product: dict[str, object], report: dict[str, object], service_level: float, figure_dir: Path) -> list[Path]:
    stats = product["statistics"]
    average = float(stats["average_daily_demand"])
    deviation = float(stats["std_daily_demand"])
    forecast = product["forecast"]
    paths = [
        _plot_reorder_curves(average, deviation, forecast, service_level, figure_dir / "inventory_reorder_comparison.png"),
        _plot_safety_curves(deviation, figure_dir / "inventory_safety_stock.png"),
        _plot_positions(report["scenarios"], figure_dir / "inventory_stock_position.png"),
    ]
    return paths


def _plot_reorder_curves(
    average: float,
    deviation: float,
    forecast: Sequence[float],
    service_level: float,
    path: Path,
) -> Path:
    leads = list(range(1, 31))
    average_points = []
    forecast_points = []
    for lead in leads:
        calculated = calculate_inventory(
            average_daily_demand=average,
            std_daily_demand=deviation,
            forecast=forecast,
            current_stock=0,
            lead_time_days=lead,
            service_level=service_level,
            planning_days=0,
            method="average",
        )
        average_points.append(calculated["reorder_point_average"])
        forecast_points.append(calculated["reorder_point_forecast"])
    figure, axis = plt.subplots(figsize=(10, 4.5))
    axis.plot(leads, average_points, color="#1f4e79", linewidth=1.6, label="Average-demand reorder point")
    axis.plot(leads, forecast_points, color="#c47b2b", linewidth=1.6, label="Forecast reorder point")
    axis.set_xlabel("Lead time (days)")
    axis.set_ylabel("Reorder point (units)")
    axis.set_title("Reorder point against lead time")
    axis.legend(frameon=False)
    figure.tight_layout()
    figure.savefig(path, dpi=120)
    plt.close(figure)
    return path


def _plot_safety_curves(deviation: float, path: Path) -> Path:
    leads = list(range(0, 31))
    figure, axis = plt.subplots(figsize=(10, 4.5))
    for level, color in ((0.90, "#9bb7d4"), (0.95, "#1f4e79"), (0.99, "#c47b2b")):
        points = [safety_stock(deviation, lead, level) for lead in leads]
        axis.plot(leads, points, color=color, linewidth=1.6, label=f"{level:.0%} service level")
    axis.set_xlabel("Lead time (days)")
    axis.set_ylabel("Safety stock (units)")
    axis.set_title("Safety stock against lead time")
    axis.legend(frameon=False)
    figure.tight_layout()
    figure.savefig(path, dpi=120)
    plt.close(figure)
    return path


def _plot_positions(scenarios: list[dict[str, object]], path: Path) -> Path:
    chosen = [
        row
        for row in scenarios
        if row["scenario"] in {"earbuds_example", "low_current_stock", "stock_above_target", "long_lead_time"}
        and row["calculation"]["reorder_point"] is not None
    ]
    labels = [str(row["scenario"]).replace("_", " ") for row in chosen]
    stock = [float(row["calculation"]["current_stock"]) for row in chosen]
    reorder = [float(row["calculation"]["reorder_point"]) for row in chosen]
    target = [float(row["calculation"]["target_stock"]) for row in chosen]
    positions = list(range(len(chosen)))
    figure, axis = plt.subplots(figsize=(10, 4.5))
    width = 0.25
    axis.bar([item - width for item in positions], stock, width=width, color="#9bb7d4", label="Example current stock")
    axis.bar(positions, reorder, width=width, color="#1f4e79", label="Reorder point")
    axis.bar([item + width for item in positions], target, width=width, color="#c47b2b", label="Target stock")
    axis.set_xticks(positions)
    axis.set_xticklabels(labels, rotation=15, ha="right")
    axis.set_ylabel("Units")
    axis.set_title("Example stock against the reorder point and target")
    axis.legend(frameon=False)
    figure.tight_layout()
    figure.savefig(path, dpi=120)
    plt.close(figure)
    return path


def _scenarios_frame(scenarios: list[dict[str, object]]) -> pd.DataFrame:
    rows = []
    for scenario in scenarios:
        calculation = scenario["calculation"]
        rows.append(
            {
                "scenario": scenario["scenario"],
                "product_id": scenario["product_id"],
                "product_name": scenario["product_name"],
                "stock_source": scenario["stock_source"],
                "lead_time_source": scenario["lead_time_source"],
                "method": calculation["method"],
                "current_stock": calculation["current_stock"],
                "lead_time_days": calculation["lead_time_days"],
                "planning_days": calculation["planning_days"],
                "service_level": calculation["service_level"],
                "z_score": calculation["z_score"],
                "average_daily_demand": calculation["average_daily_demand"],
                "std_daily_demand": calculation["std_daily_demand"],
                "expected_demand_during_lead_time": calculation["expected_demand_during_lead_time"],
                "expected_demand_during_planning_period": calculation["expected_demand_during_planning_period"],
                "safety_stock": calculation["safety_stock"],
                "reorder_point": calculation["reorder_point"],
                "target_stock": calculation["target_stock"],
                "suggested_order_quantity": calculation["suggested_order_quantity"],
                "alert": calculation["alert"],
                "missing_fields": ",".join(calculation["missing_fields"]),
            }
        )
    return pd.DataFrame(rows)


def _missing_fields(
    average_daily_demand: float | None,
    std_daily_demand: float | None,
    forecast: Sequence[float] | None,
    current_stock: float | None,
    lead_time_days: float | None,
    method: str,
) -> list[str]:
    missing = []
    if average_daily_demand is None:
        missing.append("average_daily_demand")
    if std_daily_demand is None:
        missing.append("std_daily_demand")
    if current_stock is None:
        missing.append("current_stock")
    if lead_time_days is None:
        missing.append("lead_time_days")
    if method == "forecast" and not forecast:
        missing.append("forecast")
    return missing


def _require_non_negative(value: float, label: str) -> None:
    if value < 0:
        raise ValueError(f"The {label} cannot be negative.")


def _jsonable(value: object) -> object:
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        return round(value, 6)
    return value


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Calculate example inventory recommendations from the prepared demand series.")
    parser.add_argument("--product-id", default="P00001")
    parser.add_argument("--stock", type=float, default=8)
    parser.add_argument("--lead-time", type=float, default=7)
    parser.add_argument("--service-level", type=float, default=0.95)
    parser.add_argument("--planning-days", type=float, default=7)
    parser.add_argument("--on-order", type=float, default=0)
    return parser.parse_args()


if __name__ == "__main__":
    arguments = _parse_args()
    written = run_inventory(
        product_id=arguments.product_id,
        current_stock=arguments.stock,
        lead_time_days=arguments.lead_time,
        service_level=arguments.service_level,
        planning_days=arguments.planning_days,
        on_order=arguments.on_order,
    )
    product = written["product"]["calculation"]
    print(written["product"]["product_id"], product["alert"])
    print("reorder_point", product["reorder_point"])
    print("order_quantity", product["suggested_order_quantity"])
    print("missing", product["missing_fields"])
