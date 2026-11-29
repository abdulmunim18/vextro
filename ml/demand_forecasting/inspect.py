"""Inspect the Kaggle Amazon sales file. This does not fit a forecast."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

DEFAULT_CSV = (
    Path(__file__).resolve().parents[2]
    / ".cache"
    / "kagglehub"
    / "datasets"
    / "rohiteng"
    / "amazon-sales-dataset"
    / "versions"
    / "1"
    / "Amazon.csv"
)
ARTIFACT = Path(__file__).resolve().parents[1] / "artifacts" / "demand_forecasting" / "inspection.json"


def inspect_sales(csv_path: Path) -> dict[str, object]:
    """Measure the sales file that is on disk. Missing columns stay missing."""

    frame = pd.read_csv(csv_path)
    columns = [str(column) for column in frame.columns]
    dates = _dates(frame)
    quantity = _numbers(frame, "Quantity")
    total = _numbers(frame, "TotalAmount")
    price = _numbers(frame, "UnitPrice")
    report: dict[str, object] = {
        "source": "kaggle:rohiteng/amazon-sales-dataset",
        "source_url": "https://www.kaggle.com/datasets/rohiteng/amazon-sales-dataset",
        "file_name": csv_path.name,
        "file_bytes": csv_path.stat().st_size,
        "records": int(len(frame)),
        "columns": columns,
        "dtypes": {column: str(frame[column].dtype) for column in columns},
        "missing_values": {column: int(frame[column].isna().sum()) for column in columns},
        "duplicate_rows": int(frame.duplicated().sum()),
        "dates": dates,
        "quantity": _quantity_report(frame, quantity),
        "sales": _sales_report(frame, total, price, quantity),
        "identifiers": _identifiers(frame),
        "coverage": _coverage(frame, dates, quantity),
        "amount_identity": _amount_identity(frame, quantity, price),
        "geography": _geography(frame),
        "fields_present": _fields_present(columns),
    }
    return report


def write_inspection(csv_path: Path = DEFAULT_CSV, destination: Path = ARTIFACT) -> dict[str, object]:
    report = inspect_sales(csv_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def _dates(frame: pd.DataFrame) -> dict[str, object]:
    if "OrderDate" not in frame.columns:
        return {"column_present": False}
    parsed = pd.to_datetime(frame["OrderDate"], errors="coerce")
    valid = parsed.dropna()
    if valid.empty:
        return {
            "column_present": True,
            "invalid_dates": int(parsed.isna().sum()),
            "unique_dates": 0,
        }
    start = valid.min()
    end = valid.max()
    span = int((end.normalize() - start.normalize()).days) + 1
    unique = pd.Series(valid.dt.normalize().unique())
    observed = set(unique)
    full = set(pd.date_range(start.normalize(), end.normalize(), freq="D"))
    missing_days = sorted(full - observed)
    gaps = _gap_lengths(sorted(observed))
    return {
        "column_present": True,
        "invalid_dates": int(parsed.isna().sum()),
        "min": str(start.date()),
        "max": str(end.date()),
        "unique_dates": int(valid.dt.normalize().nunique()),
        "calendar_days": span,
        "missing_calendar_days": len(missing_days),
        "longest_missing_run": max(gaps) if gaps else 0,
        "orders_by_year": _count_by(valid.dt.year),
        "quantity_by_month": _quantity_by_calendar(frame, parsed),
        "quantity_by_weekday": _quantity_by_weekday(frame, parsed),
    }


def _quantity_report(frame: pd.DataFrame, quantity: pd.Series | None) -> dict[str, object]:
    if quantity is None:
        return {"column_present": False}
    numeric = pd.to_numeric(frame["Quantity"], errors="coerce")
    invalid = int(numeric.isna().sum())
    negative = int((numeric < 0).sum())
    zero = int((numeric == 0).sum())
    fractional = int((numeric.dropna() % 1 != 0).sum())
    clean = numeric.dropna()
    return {
        "column_present": True,
        "invalid_quantities": invalid,
        "negative_quantities": negative,
        "zero_quantities": zero,
        "fractional_quantities": fractional,
        "min": _number(clean.min()) if not clean.empty else None,
        "max": _number(clean.max()) if not clean.empty else None,
        "mean": _number(clean.mean()) if not clean.empty else None,
        "std": _number(clean.std()) if not clean.empty else None,
        "percentiles": _percentiles(clean),
        "value_counts": {str(key): int(value) for key, value in clean.value_counts().sort_index().items()},
    }


def _sales_report(
    frame: pd.DataFrame,
    total: pd.Series | None,
    price: pd.Series | None,
    quantity: pd.Series | None,
) -> dict[str, object]:
    report: dict[str, object] = {}
    if total is None:
        report["total_amount_present"] = False
    else:
        numeric = pd.to_numeric(frame["TotalAmount"], errors="coerce")
        clean = numeric.dropna()
        report["total_amount_present"] = True
        report["invalid_total_amount"] = int(numeric.isna().sum())
        report["negative_total_amount"] = int((numeric < 0).sum())
        report["zero_total_amount"] = int((numeric == 0).sum())
        report["total_amount"] = {
            "min": _number(clean.min()) if not clean.empty else None,
            "max": _number(clean.max()) if not clean.empty else None,
            "mean": _number(clean.mean()) if not clean.empty else None,
            "median": _number(clean.median()) if not clean.empty else None,
            "std": _number(clean.std()) if not clean.empty else None,
            "sum": _number(clean.sum()) if not clean.empty else None,
            "percentiles": _percentiles(clean),
        }
    if price is not None:
        numeric = pd.to_numeric(frame["UnitPrice"], errors="coerce")
        report["invalid_unit_price"] = int(numeric.isna().sum())
        report["negative_unit_price"] = int((numeric < 0).sum())
        report["zero_unit_price"] = int((numeric == 0).sum())
        report["unit_price"] = _distribution(numeric.dropna())
    if "Discount" in frame.columns:
        discount = pd.to_numeric(frame["Discount"], errors="coerce")
        report["discount_value_counts"] = {
            str(key): int(value) for key, value in discount.value_counts(dropna=False).sort_index().items()
        }
    if quantity is not None and "OrderStatus" in frame.columns:
        numeric = pd.to_numeric(frame["Quantity"], errors="coerce")
        grouped = frame.assign(_quantity=numeric).groupby("OrderStatus", dropna=False)["_quantity"].sum()
        report["quantity_by_order_status"] = {str(key): _number(value) for key, value in grouped.items()}
        report["rows_by_order_status"] = {
            str(key): int(value) for key, value in frame["OrderStatus"].value_counts(dropna=False).items()
        }
    return report


def _identifiers(frame: pd.DataFrame) -> dict[str, object]:
    report: dict[str, object] = {}
    if "OrderID" in frame.columns:
        report["duplicate_order_ids"] = int(frame["OrderID"].duplicated().sum())
        report["unique_order_ids"] = int(frame["OrderID"].nunique(dropna=True))
    for column in ("ProductID", "ProductName", "Category", "Brand", "CustomerID", "SellerID", "Country"):
        if column in frame.columns:
            report[f"unique_{column}"] = int(frame[column].nunique(dropna=True))
    if {"ProductID", "ProductName"}.issubset(frame.columns):
        names = frame.groupby("ProductID")["ProductName"].nunique(dropna=True)
        report["product_ids_with_multiple_names"] = int((names > 1).sum())
    if {"ProductID", "Category"}.issubset(frame.columns):
        categories = frame.groupby("ProductID")["Category"].nunique(dropna=True)
        report["product_ids_with_multiple_categories"] = int((categories > 1).sum())
        report["categories_per_product"] = _distribution(categories)
    if {"ProductID", "Brand"}.issubset(frame.columns):
        brands = frame.groupby("ProductID")["Brand"].nunique(dropna=True)
        report["brands_per_product"] = _distribution(brands)
    if "SellerID" in frame.columns:
        report["orders_per_seller"] = _distribution(frame.groupby("SellerID").size())
    if {"ProductName", "Category"}.issubset(frame.columns):
        pairs = (
            frame.groupby(["ProductName", "Category"], dropna=False)
            .size()
            .reset_index(name="rows")
            .sort_values(["ProductName", "rows"], ascending=[True, False])
        )
        report["product_name_categories"] = [
            {"product_name": str(row.ProductName), "category": str(row.Category), "rows": int(row.rows)}
            for row in pairs.itertuples(index=False)
        ]
    return report


def _coverage(frame: pd.DataFrame, dates: dict[str, object], quantity: pd.Series | None) -> dict[str, object]:
    if "OrderDate" not in frame.columns or "ProductID" not in frame.columns or quantity is None:
        return {"available": False}
    parsed = pd.to_datetime(frame["OrderDate"], errors="coerce")
    numeric = pd.to_numeric(frame["Quantity"], errors="coerce")
    usable = frame.loc[parsed.notna() & numeric.notna(), ["ProductID"]].copy()
    usable["date"] = parsed.loc[usable.index].dt.normalize()
    usable["quantity"] = numeric.loc[usable.index]
    daily = usable.groupby(["ProductID", "date"], as_index=False)["quantity"].sum()
    orders = usable.groupby("ProductID").size()
    product_days = daily.groupby("ProductID")["date"].nunique()
    span = daily.groupby("ProductID")["date"].agg(lambda values: int((values.max() - values.min()).days) + 1)
    covered = product_days / span.replace(0, np.nan)
    totals = daily.groupby("ProductID")["quantity"].sum()
    market = usable.groupby("date")["quantity"].sum().sort_index()
    lags = _autocorrelation(market)
    delivered_lags = None
    if "OrderStatus" in frame.columns:
        delivered = usable.loc[frame.loc[usable.index, "OrderStatus"].eq("Delivered")]
        if not delivered.empty:
            delivered_lags = _autocorrelation(delivered.groupby("date")["quantity"].sum().sort_index())
    return {
        "available": True,
        "daily_product_rows": int(len(daily)),
        "orders_per_product": _distribution(orders),
        "sale_days_per_product": _distribution(product_days),
        "span_days_per_product": _distribution(span),
        "share_of_span_with_a_sale": _distribution(covered.dropna()),
        "quantity_per_product": _distribution(totals),
        "market_daily_quantity": _distribution(market),
        "market_daily_autocorrelation": lags,
        "delivered_daily_autocorrelation": delivered_lags,
        "products_with_a_sale_on_every_calendar_day": int(
            (product_days == dates.get("calendar_days")).sum()
        ),
    }


def _amount_identity(
    frame: pd.DataFrame,
    quantity: pd.Series | None,
    price: pd.Series | None,
) -> dict[str, object]:
    required = {"Quantity", "UnitPrice", "Discount", "Tax", "ShippingCost", "TotalAmount"}
    if quantity is None or price is None or not required.issubset(frame.columns):
        return {"checked": False}
    numeric = frame[list(required)].apply(pd.to_numeric, errors="coerce")
    complete = numeric.dropna()
    gross = complete["Quantity"] * complete["UnitPrice"]
    discounted = gross * (1 - complete["Discount"])
    candidates = {
        "quantity_times_unit_price": gross,
        "discounted_plus_tax_plus_shipping": discounted + complete["Tax"] + complete["ShippingCost"],
        "discounted_plus_tax": discounted + complete["Tax"],
        "gross_plus_tax_plus_shipping": gross + complete["Tax"] + complete["ShippingCost"],
    }
    matches = {}
    for name, candidate in candidates.items():
        matches[name] = int((candidate - complete["TotalAmount"]).abs().le(0.02).sum())
    return {"checked": True, "rows_checked": int(len(complete)), "rows_within_0_02": matches}


def _geography(frame: pd.DataFrame) -> dict[str, object]:
    if "Country" not in frame.columns:
        return {"country_present": False}
    report: dict[str, object] = {
        "country_present": True,
        "rows_by_country": {
            str(key): int(value) for key, value in frame["Country"].value_counts(dropna=False).items()
        },
    }
    if "City" in frame.columns:
        countries_per_city = frame.groupby("City")["Country"].nunique(dropna=True)
        report["cities"] = int(frame["City"].nunique(dropna=True))
        report["cities_with_multiple_countries"] = int((countries_per_city > 1).sum())
        report["countries_per_city"] = _distribution(countries_per_city)
    if "State" in frame.columns:
        countries_per_state = frame.groupby("State")["Country"].nunique(dropna=True)
        report["states"] = int(frame["State"].nunique(dropna=True))
        report["states_with_multiple_countries"] = int((countries_per_state > 1).sum())
        report["countries_per_state"] = _distribution(countries_per_state)
    return report


def _fields_present(columns: list[str]) -> dict[str, bool]:
    folded = {column.casefold() for column in columns}
    wanted = {
        "order_date": "orderdate" in folded,
        "product_id": "productid" in folded,
        "product_name": "productname" in folded,
        "category": "category" in folded,
        "quantity": "quantity" in folded,
        "unit_price": "unitprice" in folded,
        "customer_id": "customerid" in folded,
        "total_amount": "totalamount" in folded,
        "seller_id": "sellerid" in folded,
        "business_id": "businessid" in folded or "organizationid" in folded,
        "sku": "sku" in folded,
        "current_stock": any(name in folded for name in ("stock", "currentstock", "stocklevel", "inventory")),
        "reorder_level": "reorderlevel" in folded,
        "supplier": any("supplier" in name for name in folded),
        "lead_time": any("lead" in name for name in folded),
        "currency": "currency" in folded,
    }
    return wanted


def _quantity_by_calendar(frame: pd.DataFrame, parsed: pd.Series) -> dict[str, float]:
    if "Quantity" not in frame.columns:
        return {}
    numeric = pd.to_numeric(frame["Quantity"], errors="coerce")
    grouped = numeric.groupby(parsed.dt.to_period("M")).sum()
    return {str(key): _number(value) for key, value in grouped.items() if pd.notna(key)}


def _quantity_by_weekday(frame: pd.DataFrame, parsed: pd.Series) -> dict[str, float]:
    if "Quantity" not in frame.columns:
        return {}
    numeric = pd.to_numeric(frame["Quantity"], errors="coerce")
    names = {0: "Monday", 1: "Tuesday", 2: "Wednesday", 3: "Thursday", 4: "Friday", 5: "Saturday", 6: "Sunday"}
    grouped = numeric.groupby(parsed.dt.dayofweek).sum()
    return {names[int(key)]: _number(value) for key, value in grouped.items() if pd.notna(key)}


def _autocorrelation(series: pd.Series) -> dict[str, float | None]:
    lags = {}
    for lag in (7, 30, 365):
        if len(series) > lag:
            lags[str(lag)] = _number(series.corr(series.shift(lag)))
    return lags


def _gap_lengths(days: list[pd.Timestamp]) -> list[int]:
    gaps = []
    for earlier, later in zip(days, days[1:], strict=False):
        missing = int((later - earlier).days) - 1
        if missing > 0:
            gaps.append(missing)
    return gaps


def _count_by(values: pd.Series) -> dict[str, int]:
    return {str(key): int(value) for key, value in values.value_counts(dropna=False).sort_index().items()}


def _percentiles(values: pd.Series) -> dict[str, float | None]:
    if values.empty:
        return {}
    points = (0, 25, 50, 75, 90, 95, 99, 100)
    quantiles = values.quantile([point / 100 for point in points])
    return {str(point): _number(quantiles.loc[point / 100]) for point in points}


def _distribution(values: pd.Series) -> dict[str, float | int | None]:
    clean = pd.to_numeric(values, errors="coerce").dropna()
    if clean.empty:
        return {"count": 0}
    return {
        "count": int(clean.shape[0]),
        "min": _number(clean.min()),
        "p25": _number(clean.quantile(0.25)),
        "median": _number(clean.median()),
        "mean": _number(clean.mean()),
        "p75": _number(clean.quantile(0.75)),
        "max": _number(clean.max()),
    }


def _numbers(frame: pd.DataFrame, column: str) -> pd.Series | None:
    if column not in frame.columns:
        return None
    return pd.to_numeric(frame[column], errors="coerce")


def _number(value: object) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return round(number, 6)


if __name__ == "__main__":
    result = write_inspection()
    print(json.dumps({key: result[key] for key in ("records", "columns", "duplicate_rows")}, indent=2))
    print("wrote", ARTIFACT)
