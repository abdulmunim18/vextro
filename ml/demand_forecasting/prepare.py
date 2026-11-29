"""Build one daily demand series per product. This does not fit a forecast.

Demand is the quantity on orders whose status is Delivered, Shipped, or
Pending. Cancelled orders are not sales. Returned orders were reversed, and
this file has no separate return date, so those units are not kept as net
demand. Every excluded row is counted.

A missing product-day becomes zero only when two things are true: the file
records at least one valid order on that date, and the date is on or between
that product's own first and last valid order. Days before a product appears,
days after its last order, and dates with no recorded orders are left out.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from demand_forecasting.inspect import DEFAULT_CSV

PREPARED_DIR = Path(__file__).resolve().parents[1] / "artifacts" / "demand_forecasting" / "prepared"
FIGURE_DIR = Path(__file__).resolve().parents[1] / "figures"
DEMAND_STATUSES = frozenset({"Delivered", "Shipped", "Pending"})
REVERSED_STATUSES = frozenset({"Cancelled", "Returned"})
TRAIN_FRACTION = 0.70
VALIDATION_FRACTION = 0.15
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
STRUCTURAL_EXCLUSIONS = frozenset(
    {
        "invalid_date",
        "missing_product_id",
        "invalid_quantity",
        "negative_quantity",
        "zero_quantity",
        "fractional_quantity",
    }
)


def prepare_sales_file(
    csv_path: Path = DEFAULT_CSV,
    destination: Path = PREPARED_DIR,
    figure_dir: Path = FIGURE_DIR,
) -> dict[str, object]:
    """Clean the sales file, write the daily panel, and save the EDA figures."""

    raw = pd.read_csv(csv_path)
    prepared = prepare_transactions(raw)
    destination.mkdir(parents=True, exist_ok=True)
    figure_dir.mkdir(parents=True, exist_ok=True)
    _write_panel(prepared["panel"], destination)
    save_figures(prepared["panel"], prepared["demand_lines"], figure_dir)
    report = prepared["report"]
    report["source_file"] = str(csv_path)
    report["outputs"] = {
        "daily_demand": str(destination / "daily_demand.csv"),
        "catalog": str(destination / "product_catalog.csv"),
        "train": str(destination / "daily_demand_train.csv"),
        "validation": str(destination / "daily_demand_validation.csv"),
        "test": str(destination / "daily_demand_test.csv"),
        "figures": [str(path) for path in sorted(figure_dir.glob("demand_*.png"))],
    }
    (destination / "preparation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def prepare_transactions(raw: pd.DataFrame) -> dict[str, object]:
    """Return the daily panel, the kept order lines, and the transformation report."""

    frame, cleaning = _clean_transactions(raw)
    structural = frame.loc[~frame["row_disposition"].isin(STRUCTURAL_EXCLUSIONS)].copy()
    demand_lines = structural.loc[structural["row_disposition"].eq("keep")].copy()
    demand_lines = demand_lines.sort_values(["product_id", "order_date", "order_id"], kind="mergesort")
    panel, calendar = _daily_panel(structural, demand_lines)
    panel = _assign_split(panel)
    report = {
        "transformations": _transformations(),
        "cleaning": cleaning,
        "calendar": calendar,
        "seasonality": _seasonality(panel),
        "category_demand": _category_demand(demand_lines),
        "split": _split_summary(panel),
        "aggregation_example": _aggregation_example(demand_lines),
        "rows": {
            "raw": int(len(raw)),
            "structurally_valid": int(len(structural)),
            "demand_lines": int(len(demand_lines)),
            "daily_rows": int(len(panel)),
        },
    }
    return {"panel": panel, "demand_lines": demand_lines, "report": report}


def save_figures(panel: pd.DataFrame, demand_lines: pd.DataFrame, figure_dir: Path) -> None:
    """Save the exploratory charts. These charts are not model inputs."""

    figure_dir.mkdir(parents=True, exist_ok=True)
    market = panel.groupby("date", as_index=True)["daily_demand"].sum().sort_index()
    _plot_daily_trend(market, figure_dir / "demand_daily_trend.png")
    _plot_weekly(market, figure_dir / "demand_weekly_pattern.png")
    _plot_monthly(market, figure_dir / "demand_monthly_pattern.png")
    _plot_products(panel, figure_dir / "demand_by_product.png")
    _plot_categories(demand_lines, figure_dir / "demand_by_category.png")
    _plot_distribution(panel, figure_dir / "demand_distribution.png")
    _plot_seasonality(market, figure_dir / "demand_seasonality.png")


def _clean_transactions(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, object]]:
    required = {"OrderID", "OrderDate", "ProductID", "ProductName", "Quantity", "OrderStatus"}
    missing = required - set(raw.columns)
    if missing:
        raise ValueError("The sales file is missing: " + ", ".join(sorted(missing)))
    frame = raw.copy()
    exact_duplicates = int(frame.duplicated().sum())
    frame = frame.drop_duplicates(keep="first")
    frame["order_id"] = frame["OrderID"].map(lambda value: "" if pd.isna(value) else str(value).strip())
    identified = frame["order_id"].ne("")
    repeated = identified & frame["order_id"].duplicated(keep=False)
    duplicate_order_ids = int(frame.loc[repeated, "order_id"].nunique())
    duplicate_order_rows = int(repeated.sum())
    frame = frame.loc[~repeated].copy()
    frame["order_date"] = pd.to_datetime(frame["OrderDate"], errors="coerce").dt.normalize()
    frame["quantity_number"] = pd.to_numeric(frame["Quantity"], errors="coerce")
    frame["product_id"] = frame["ProductID"].map(lambda value: "" if pd.isna(value) else str(value).strip())
    frame["product_name"] = frame["ProductName"].map(lambda value: "" if pd.isna(value) else str(value).strip())
    frame["order_status"] = frame["OrderStatus"].map(lambda value: "" if pd.isna(value) else str(value).strip())
    if "Category" in frame.columns:
        frame["category"] = frame["Category"].map(lambda value: "" if pd.isna(value) else str(value).strip())
    else:
        frame["category"] = ""
    frame["row_disposition"] = _row_disposition(frame)
    names = frame.loc[frame["product_id"].ne("")].groupby("product_id")["product_name"].nunique()
    excluded = frame.loc[frame["row_disposition"].eq("excluded_status")]
    kept = frame.loc[frame["row_disposition"].eq("keep")]
    cleaning = {
        "raw_rows": int(len(raw)),
        "exact_duplicate_rows_removed": exact_duplicates,
        "order_ids_with_more_than_one_row": duplicate_order_ids,
        "rows_removed_because_the_order_id_was_repeated": duplicate_order_rows,
        "missing_values_in_raw_file": {column: int(raw[column].isna().sum()) for column in raw.columns},
        "disposition_counts": {
            str(key): int(value) for key, value in frame["row_disposition"].value_counts().items()
        },
        "kept_rows_by_status": {str(key): int(value) for key, value in kept["order_status"].value_counts().items()},
        "kept_quantity_by_status": {
            str(key): int(value) for key, value in kept.groupby("order_status")["quantity_number"].sum().items()
        },
        "excluded_rows_by_status": {
            str(key): int(value) for key, value in excluded["order_status"].value_counts().items()
        },
        "excluded_quantity_by_status": {
            str(key): int(value) for key, value in excluded.groupby("order_status")["quantity_number"].sum().items()
        },
        "product_ids_with_more_than_one_name": int((names > 1).sum()),
        "demand_statuses": sorted(DEMAND_STATUSES),
        "excluded_statuses": sorted(REVERSED_STATUSES),
    }
    return frame, cleaning


def _row_disposition(frame: pd.DataFrame) -> pd.Series:
    reason = pd.Series("keep", index=frame.index)
    quantity = frame["quantity_number"]
    reason = reason.mask(frame["order_date"].isna(), "invalid_date")
    reason = reason.mask(reason.eq("keep") & frame["product_id"].eq(""), "missing_product_id")
    reason = reason.mask(reason.eq("keep") & quantity.isna(), "invalid_quantity")
    reason = reason.mask(reason.eq("keep") & quantity.lt(0), "negative_quantity")
    reason = reason.mask(reason.eq("keep") & quantity.eq(0), "zero_quantity")
    reason = reason.mask(reason.eq("keep") & quantity.notna() & quantity.mod(1).ne(0), "fractional_quantity")
    status = frame["order_status"]
    reason = reason.mask(reason.eq("keep") & status.isin(REVERSED_STATUSES), "excluded_status")
    known = DEMAND_STATUSES | REVERSED_STATUSES
    reason = reason.mask(reason.eq("keep") & ~status.isin(known), "unclassified_status")
    return reason


def _daily_panel(structural: pd.DataFrame, demand_lines: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, object]]:
    if structural.empty:
        empty = pd.DataFrame(
            columns=["product_id", "product_name", "date", "daily_demand", "demand_source", "split"]
        )
        return empty, {"recorded_days": 0}
    recorded = pd.DatetimeIndex(pd.to_datetime(structural["order_date"].dropna().unique())).sort_values()
    windows = structural.groupby("product_id")["order_date"].agg(first="min", last="max")
    name_map = _product_names(structural)
    pieces = []
    skipped_not_operating = 0
    for product_id, bounds in windows.iterrows():
        span = pd.date_range(bounds["first"], bounds["last"], freq="D")
        operating = span[span.isin(recorded)]
        skipped_not_operating += int(len(span) - len(operating))
        pieces.append(pd.DataFrame({"product_id": product_id, "date": operating}))
    panel = pd.concat(pieces, ignore_index=True)
    observed = demand_lines.groupby(["product_id", "order_date"], as_index=False)["quantity_number"].sum()
    observed = observed.rename(columns={"order_date": "date", "quantity_number": "observed_quantity"})
    panel = panel.merge(observed, how="left", on=["product_id", "date"])
    panel["demand_source"] = np.where(panel["observed_quantity"].isna(), "zero_on_operating_day", "observed")
    panel["daily_demand"] = panel["observed_quantity"].fillna(0).astype(int)
    panel["product_name"] = panel["product_id"].map(name_map)
    panel = panel.loc[:, ["product_id", "product_name", "date", "daily_demand", "demand_source"]]
    panel = panel.sort_values(["product_id", "date"], kind="mergesort").reset_index(drop=True)
    market_start = recorded.min()
    market_end = recorded.max()
    days_before = int(((windows["first"] - market_start).dt.days).clip(lower=0).sum())
    days_after = int(((market_end - windows["last"]).dt.days).clip(lower=0).sum())
    calendar = {
        "recorded_days": int(len(recorded)),
        "first_recorded_day": str(market_start.date()),
        "last_recorded_day": str(market_end.date()),
        "calendar_days_in_span": int((market_end - market_start).days) + 1,
        "span_days_with_no_recorded_order": int((market_end - market_start).days + 1 - len(recorded)),
        "product_days_left_out_because_the_day_had_no_orders": skipped_not_operating,
        "product_days_before_the_product_first_order": days_before,
        "product_days_after_the_product_last_order": days_after,
        "products_starting_after_the_first_recorded_day": _edge_products(windows, name_map, "first", market_start, "after"),
        "products_ending_before_the_last_recorded_day": _edge_products(windows, name_map, "last", market_end, "before"),
        "observed_product_days": int((panel["demand_source"] == "observed").sum()),
        "zero_product_days": int((panel["demand_source"] == "zero_on_operating_day").sum()),
        "daily_demand_sum": int(panel["daily_demand"].sum()),
        "demand_line_quantity_sum": int(demand_lines["quantity_number"].sum()) if not demand_lines.empty else 0,
    }
    return panel, calendar


def _edge_products(
    windows: pd.DataFrame,
    name_map: dict[str, str],
    column: str,
    boundary: pd.Timestamp,
    side: str,
) -> list[dict[str, object]]:
    if side == "after":
        chosen = windows.loc[windows[column] > boundary]
    else:
        chosen = windows.loc[windows[column] < boundary]
    rows = []
    for product_id, bounds in chosen.sort_values(column).iterrows():
        rows.append(
            {
                "product_id": str(product_id),
                "product_name": name_map.get(str(product_id), ""),
                "first_date": str(pd.Timestamp(bounds["first"]).date()),
                "last_date": str(pd.Timestamp(bounds["last"]).date()),
            }
        )
    return rows


def _product_names(structural: pd.DataFrame) -> dict[str, str]:
    names: dict[str, str] = {}
    for product_id, group in structural.groupby("product_id"):
        choices = sorted({name for name in group["product_name"] if name})
        names[str(product_id)] = choices[0] if len(choices) == 1 else ""
    return names


def _assign_split(panel: pd.DataFrame) -> pd.DataFrame:
    if panel.empty:
        panel = panel.copy()
        panel["split"] = pd.Series(dtype="object")
        return panel
    dates = pd.Index(sorted(panel["date"].unique()))
    train_end = int(len(dates) * TRAIN_FRACTION)
    validation_end = int(len(dates) * (TRAIN_FRACTION + VALIDATION_FRACTION))
    train_end = min(train_end, max(len(dates) - 2, 0))
    validation_end = min(max(validation_end, train_end + 1), len(dates) - 1)
    labels = pd.Series("test", index=dates)
    labels.iloc[:train_end] = "train"
    labels.iloc[train_end:validation_end] = "validation"
    assigned = panel.copy()
    assigned["split"] = assigned["date"].map(labels)
    return assigned


def _split_summary(panel: pd.DataFrame) -> dict[str, object]:
    if panel.empty:
        return {"parts": []}
    parts = []
    for name in ("train", "validation", "test"):
        subset = panel.loc[panel["split"].eq(name)]
        if subset.empty:
            continue
        parts.append(
            {
                "split": name,
                "first_date": str(subset["date"].min().date()),
                "last_date": str(subset["date"].max().date()),
                "distinct_dates": int(subset["date"].nunique()),
                "rows": int(len(subset)),
                "daily_demand_sum": int(subset["daily_demand"].sum()),
            }
        )
    return {
        "rule": (
            "The distinct dates in the panel are ordered. The first 70 percent "
            "are training, the next 15 percent are validation, and the last 15 "
            "percent are test. The cut is the date, so every product on that "
            "date stays in the same part."
        ),
        "fractions": {"train": TRAIN_FRACTION, "validation": VALIDATION_FRACTION, "test": 0.15},
        "parts": parts,
    }


def _seasonality(panel: pd.DataFrame) -> dict[str, object]:
    if panel.empty:
        return {"available": False}
    market = panel.groupby("date")["daily_demand"].sum().sort_index()
    weekday = market.groupby(market.index.dayofweek).mean()
    month = market.groupby(market.index.month).mean()
    year = market.groupby(market.index.year).sum()
    return {
        "available": True,
        "weekday_mean_daily_demand": {WEEKDAYS[int(key)]: _number(value) for key, value in weekday.items()},
        "month_mean_daily_demand": {str(int(key)): _number(value) for key, value in month.items()},
        "year_total_demand": {str(int(key)): int(value) for key, value in year.items()},
        "autocorrelation": _autocorrelation(market),
        "calendar_dates": _calendar_dates(market),
        "holiday_calendar_joined": False,
    }


def _calendar_dates(market: pd.Series) -> list[dict[str, object]]:
    """Compare a few calendar dates with an ordinary day. No country calendar is used."""

    overall = _number(market.mean())
    rows = []
    for month, day, label in ((1, 1, "1 January"), (12, 25, "25 December")):
        chosen = market.loc[(market.index.month == month) & (market.index.day == day)]
        rows.append(
            {
                "label": label,
                "occurrences": int(len(chosen)),
                "mean_daily_demand": _number(chosen.mean()) if len(chosen) else None,
                "all_days_mean": overall,
            }
        )
    return rows


def _category_demand(demand_lines: pd.DataFrame) -> dict[str, object]:
    if demand_lines.empty or "category" not in demand_lines.columns:
        return {"available": False}
    totals = demand_lines.groupby("category")["quantity_number"].sum().sort_values(ascending=False)
    per_product = demand_lines.groupby("product_id")["category"].nunique()
    return {
        "available": True,
        "note": (
            "Category is the label on the order line. In this file it is not a "
            "fixed attribute of the product, so these totals are not a category forecast."
        ),
        "categories_per_product": _distribution(per_product),
        "quantity_by_category": {str(key): int(value) for key, value in totals.items()},
    }


def _aggregation_example(demand_lines: pd.DataFrame) -> dict[str, object] | None:
    if demand_lines.empty:
        return None
    counts = demand_lines.groupby(["product_id", "order_date"]).size()
    repeated = counts[counts > 1]
    if repeated.empty:
        return None
    product_id, order_date = repeated.index[0]
    lines = demand_lines.loc[
        demand_lines["product_id"].eq(product_id) & demand_lines["order_date"].eq(order_date),
        ["order_id", "quantity_number", "product_name"],
    ]
    return {
        "product_id": str(product_id),
        "product_name": str(lines["product_name"].iloc[0]),
        "date": str(pd.Timestamp(order_date).date()),
        "line_quantities": [int(value) for value in lines["quantity_number"]],
        "daily_demand": int(lines["quantity_number"].sum()),
    }


def _plot_daily_trend(market: pd.Series, path: Path) -> None:
    trailing_7 = market.rolling(7, min_periods=7).mean()
    trailing_30 = market.rolling(30, min_periods=30).mean()
    figure, axis = plt.subplots(figsize=(11, 4))
    axis.plot(market.index, market.to_numpy(), color="#9bb7d4", linewidth=0.8, label="Daily demand")
    axis.plot(trailing_7.index, trailing_7.to_numpy(), color="#1f4e79", linewidth=1.4, label="Trailing 7-day mean")
    axis.plot(trailing_30.index, trailing_30.to_numpy(), color="#c47b2b", linewidth=1.4, label="Trailing 30-day mean")
    axis.set_title("Market daily demand, synthetic sales file")
    axis.set_ylabel("Units")
    axis.legend(frameon=False)
    figure.tight_layout()
    figure.savefig(path, dpi=120)
    plt.close(figure)


def _plot_weekly(market: pd.Series, path: Path) -> None:
    means = market.groupby(market.index.dayofweek).mean()
    figure, axis = plt.subplots(figsize=(8, 4))
    axis.bar([WEEKDAYS[int(key)] for key in means.index], means.to_numpy(), color="#1f4e79")
    axis.set_title("Mean market demand by weekday")
    axis.set_ylabel("Units per day")
    figure.tight_layout()
    figure.savefig(path, dpi=120)
    plt.close(figure)


def _plot_monthly(market: pd.Series, path: Path) -> None:
    monthly = market.resample("MS").sum()
    figure, axis = plt.subplots(figsize=(11, 4))
    axis.plot(monthly.index, monthly.to_numpy(), color="#1f4e79")
    axis.set_title("Monthly demand")
    axis.set_ylabel("Units")
    figure.tight_layout()
    figure.savefig(path, dpi=120)
    plt.close(figure)


def _plot_products(panel: pd.DataFrame, path: Path) -> None:
    totals = panel.groupby(["product_id", "product_name"])["daily_demand"].sum().sort_values()
    labels = [f"{product_id} {name}".strip() for product_id, name in totals.index]
    figure, axis = plt.subplots(figsize=(10, 12))
    axis.barh(labels, totals.to_numpy(), color="#1f4e79")
    axis.set_title("Total demand by product")
    axis.set_xlabel("Units")
    axis.tick_params(axis="y", labelsize=7)
    figure.tight_layout()
    figure.savefig(path, dpi=120)
    plt.close(figure)


def _plot_categories(demand_lines: pd.DataFrame, path: Path) -> None:
    if demand_lines.empty:
        return
    totals = demand_lines.groupby("category")["quantity_number"].sum().sort_values()
    figure, axis = plt.subplots(figsize=(8, 4))
    axis.barh(totals.index.astype(str), totals.to_numpy(), color="#1f4e79")
    axis.set_title("Quantity by the category written on the order")
    axis.set_xlabel("Units")
    figure.tight_layout()
    figure.savefig(path, dpi=120)
    plt.close(figure)


def _plot_distribution(panel: pd.DataFrame, path: Path) -> None:
    figure, axes = plt.subplots(1, 2, figsize=(11, 4))
    high = int(panel["daily_demand"].max()) + 2
    axes[0].hist(panel["daily_demand"], bins=range(0, high), color="#1f4e79")
    axes[0].set_title("Product-days, including zeros")
    axes[0].set_xlabel("Daily demand")
    axes[0].set_ylabel("Product-days")
    observed = panel.loc[panel["demand_source"].eq("observed"), "daily_demand"]
    if observed.empty:
        axes[1].set_title("No product-day has an order")
    else:
        axes[1].hist(observed, bins=range(int(observed.min()), int(observed.max()) + 2), color="#1f4e79")
        axes[1].set_title("Product-days with an order")
        axes[1].set_xlabel("Daily demand")
    figure.tight_layout()
    figure.savefig(path, dpi=120)
    plt.close(figure)


def _plot_seasonality(market: pd.Series, path: Path) -> None:
    weekday = market.groupby(market.index.dayofweek).mean()
    month = market.groupby(market.index.month).mean()
    year = market.groupby(market.index.year).sum()
    figure, axes = plt.subplots(1, 3, figsize=(12, 4))
    axes[0].bar([WEEKDAYS[int(key)][:3] for key in weekday.index], weekday.to_numpy(), color="#1f4e79")
    axes[0].set_title("Weekday mean")
    axes[0].tick_params(axis="x", labelsize=8)
    axes[1].bar([str(int(key)) for key in month.index], month.to_numpy(), color="#1f4e79")
    axes[1].set_title("Month mean")
    axes[2].bar([str(int(key)) for key in year.index], year.to_numpy(), color="#1f4e79")
    axes[2].set_title("Year total")
    for axis in axes:
        axis.set_ylabel("Units")
    figure.tight_layout()
    figure.savefig(path, dpi=120)
    plt.close(figure)


def _write_panel(panel: pd.DataFrame, destination: Path) -> None:
    output = panel.copy()
    output["date"] = output["date"].dt.strftime("%Y-%m-%d")
    output.to_csv(destination / "daily_demand.csv", index=False)
    for name in ("train", "validation", "test"):
        output.loc[output["split"].eq(name)].to_csv(destination / f"daily_demand_{name}.csv", index=False)
    catalog = (
        panel.groupby(["product_id", "product_name"], as_index=False)
        .agg(
            first_date=("date", "min"),
            last_date=("date", "max"),
            observed_days=("demand_source", lambda values: int(values.eq("observed").sum())),
            zero_days=("demand_source", lambda values: int(values.eq("zero_on_operating_day").sum())),
            total_demand=("daily_demand", "sum"),
        )
        .sort_values("product_id")
    )
    catalog["first_date"] = catalog["first_date"].dt.strftime("%Y-%m-%d")
    catalog["last_date"] = catalog["last_date"].dt.strftime("%Y-%m-%d")
    catalog.to_csv(destination / "product_catalog.csv", index=False)


def _transformations() -> list[dict[str, str]]:
    return [
        {
            "step": "date_conversion",
            "rule": "OrderDate is parsed with errors coerced. An unparseable date is removed and counted.",
        },
        {
            "step": "numeric_conversion",
            "rule": "Quantity is parsed as a number. Text that is not a number is removed and counted.",
        },
        {
            "step": "missing_values",
            "rule": "Empty product ids are removed. The raw missing-value count is stored with the report.",
        },
        {
            "step": "duplicate_transactions",
            "rule": "An exact copy of a row is removed. An order id that appears more than once is removed with all of its rows, because the file does not say which copy is the sale.",
        },
        {
            "step": "invalid_quantity",
            "rule": "A missing, negative, zero, or fractional quantity is removed. A positive whole number is kept.",
        },
        {
            "step": "order_status",
            "rule": "Delivered, Shipped, and Pending count as demand. Cancelled is not a sale. Returned has no separate return date, so it is not counted as net units sold. Any other status is left out and counted as unclassified.",
        },
        {
            "step": "product_identification",
            "rule": "ProductID is the series key. The product name is attached only when that id has one name.",
        },
        {
            "step": "chronological_sort",
            "rule": "Kept lines are sorted by product, date, and order id. The daily panel is sorted by product and date.",
        },
        {
            "step": "daily_aggregation",
            "rule": "Quantity is summed by product id and order date.",
        },
        {
            "step": "missing_dates",
            "rule": "Inside a product's first and last valid order, a date with orders elsewhere in the file and no demand for this product is stored as zero. Dates with no orders in the file, and dates outside that product's own first and last order, are not created.",
        },
        {
            "step": "moving_averages",
            "rule": "The 7-day and 30-day means drawn on the chart use the current day and earlier days only. They are not columns in the saved CSV.",
        },
        {
            "step": "split",
            "rule": "Distinct panel dates are ordered. The earliest 70 percent are training, the next 15 percent are validation, and the last 15 percent are test.",
        },
    ]


def _autocorrelation(series: pd.Series) -> dict[str, float | None]:
    values = {}
    for lag in (7, 30, 365):
        if len(series) > lag:
            values[str(lag)] = _number(series.corr(series.shift(lag)))
    return values


def _distribution(values: pd.Series) -> dict[str, float | int | None]:
    clean = pd.to_numeric(values, errors="coerce").dropna()
    if clean.empty:
        return {"count": 0}
    return {
        "count": int(clean.shape[0]),
        "min": _number(clean.min()),
        "median": _number(clean.median()),
        "mean": _number(clean.mean()),
        "max": _number(clean.max()),
    }


def _number(value: object) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return round(number, 6)


if __name__ == "__main__":
    result = prepare_sales_file()
    print(json.dumps(result["rows"], indent=2))
    print(json.dumps(result["split"], indent=2))
