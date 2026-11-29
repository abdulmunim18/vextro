"""Forecast daily product demand with baselines and a SARIMA model.

The order is chosen on the validation window. The test window is scored
once, after that choice. No weather, holiday, or promotion series is joined.
"""

from __future__ import annotations

import json
import time
import warnings
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from statsmodels.tsa.statespace.sarimax import SARIMAX, SARIMAXResults
from statsmodels.tsa.stattools import acf

from demand_forecasting.inspect import DEFAULT_CSV
from demand_forecasting.prepare import FIGURE_DIR, PREPARED_DIR

FORECAST_DIR = PREPARED_DIR.parent / "forecast"
PANEL_CSV = PREPARED_DIR / "daily_demand.csv"
INSPECTION_JSON = PREPARED_DIR.parent / "inspection.json"
PREPARATION_JSON = PREPARED_DIR / "preparation.json"
NONSEASONAL_ORDERS = (
    (0, 0, 0),
    (1, 0, 0),
    (0, 0, 1),
    (1, 0, 1),
    (0, 1, 0),
    (1, 1, 0),
    (0, 1, 1),
    (1, 1, 1),
)
SEASONAL_ORDERS = (
    (1, 0, 0, 7),
    (0, 0, 1, 7),
    (0, 1, 0, 7),
    (1, 0, 1, 7),
)
RESIDUAL_ACF_GATE = 0.1
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
COLORS = {
    "actual": "#1f4e79",
    "naive": "#9bb7d4",
    "historical_mean": "#2f6f4e",
    "seasonal_naive_7": "#6b7c93",
    "seasonal_naive_365": "#b08968",
    "sarima": "#c47b2b",
}
COMPONENTS = (
    {
        "component": "autoregressive",
        "symbol": "p",
        "meaning": "Current demand depends on the previous p days of demand.",
    },
    {
        "component": "differencing",
        "symbol": "d",
        "meaning": "Demand is replaced by its change from the previous day, repeated d times, before the autoregressive and moving-average terms are fit.",
    },
    {
        "component": "moving_average",
        "symbol": "q",
        "meaning": "Current demand depends on the previous q one-step forecast errors.",
    },
    {
        "component": "seasonal_autoregressive",
        "symbol": "P",
        "meaning": "Current demand depends on demand at the same position in earlier seasons.",
    },
    {
        "component": "seasonal_differencing",
        "symbol": "D",
        "meaning": "Demand is replaced by its change from one season earlier, repeated D times.",
    },
    {
        "component": "seasonal_moving_average",
        "symbol": "Q",
        "meaning": "Current demand depends on the forecast errors from earlier seasons.",
    },
    {
        "component": "seasonal_period",
        "symbol": "s",
        "meaning": "The number of days in one season. The fitted seasonal candidates use 7.",
    },
)


def run_demand_forecast(
    panel_path: Path = PANEL_CSV,
    sales_path: Path = DEFAULT_CSV,
    destination: Path = FORECAST_DIR,
    figure_dir: Path = FIGURE_DIR,
    horizon: int = 30,
) -> dict[str, object]:
    """Fit the baselines and SARIMA models, score the test window, and save the artifacts."""

    panel = pd.read_csv(panel_path, parse_dates=["date"])
    source_columns = [str(column) for column in pd.read_csv(sales_path, nrows=0).columns]
    result = evaluate_demand(
        panel,
        horizon=horizon,
        source_columns=source_columns,
        model_dir=destination / "models",
        progress=True,
    )
    destination.mkdir(parents=True, exist_ok=True)
    figure_dir.mkdir(parents=True, exist_ok=True)
    result["forecasts"].to_csv(destination / "forecasts.csv", index=False)
    result["product_metrics"].to_csv(destination / "product_metrics.csv", index=False)
    summary = result["summary"]
    summary["artifacts"] = {
        "configuration": str(destination / "model_configuration.json"),
        "evaluation": str(destination / "evaluation.json"),
        "forecasts": str(destination / "forecasts.csv"),
        "product_metrics": str(destination / "product_metrics.csv"),
        "models": str(destination / "models"),
        "figures": [str(path) for path in _save_figures(panel, result, figure_dir)],
    }
    (destination / "model_configuration.json").write_text(
        json.dumps(_configuration(summary), indent=2),
        encoding="utf-8",
    )
    (destination / "evaluation.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def evaluate_demand(
    panel: pd.DataFrame,
    horizon: int = 30,
    horizons: tuple[int, ...] | None = None,
    nonseasonal_orders: tuple[tuple[int, int, int], ...] = NONSEASONAL_ORDERS,
    seasonal_orders: tuple[tuple[int, int, int, int], ...] = SEASONAL_ORDERS,
    seasonal_naive_periods: tuple[int, ...] = (7, 365),
    source_columns: list[str] | None = None,
    detail_product_id: str | None = None,
    model_dir: Path | None = None,
    progress: bool = False,
    extend_on_residual_acf: bool = True,
) -> dict[str, object]:
    """Select a SARIMA order on validation and forecast the shared test window."""

    started = time.perf_counter()
    scored_horizons = horizons if horizons is not None else _default_horizons(horizon)
    if any(value <= 0 or value > horizon for value in scored_horizons):
        raise ValueError("Each scored horizon must be between 1 and the forecast horizon.")
    frame = _prepare_panel(panel)
    detail_product_id = _detail_product(frame, detail_product_id)
    validation_origin = _shared_origin(frame, ("train",), "validation")
    test_origin = _shared_origin(frame, ("train", "validation"), "test")
    baseline_specs = _baseline_specs(seasonal_naive_periods)
    nonseasonal_specs = _nonseasonal_specs(nonseasonal_orders)
    if progress:
        print("Scoring baselines and nonseasonal SARIMA on the validation window", flush=True)
    first_stage = _score_models(
        frame, baseline_specs + nonseasonal_specs, ("train",), "validation", validation_origin, horizon, scored_horizons, progress
    )
    first_table = _aggregate(first_stage, scored_horizons, int(frame["product_id"].nunique()), baseline_specs + nonseasonal_specs)
    sarima_winner = _best(_rows_of_kind(first_table, "sarima"))
    if progress:
        print("Scoring weekly seasonal extensions", flush=True)
    seasonal_specs = _seasonal_specs(sarima_winner, seasonal_orders)
    seasonal_scored = _score_models(
        frame, seasonal_specs, ("train",), "validation", validation_origin, horizon, scored_horizons, progress
    )
    parent_rows = [row for row in first_stage if row.get("model") == sarima_winner["name"] and "mae" in row]
    seasonal_table = _aggregate(
        parent_rows + seasonal_scored,
        scored_horizons,
        int(frame["product_id"].nunique()),
        [sarima_winner, *seasonal_specs],
    )
    selected = _best(_rows_of_kind(seasonal_table, "sarima"))
    extension = _residual_extension(
        frame, selected, validation_origin, horizon, scored_horizons, extend_on_residual_acf, progress
    )
    if extension["selected"] is not None:
        selected = extension["selected"]
    baseline_table = [row for row in first_table if row["kind"] == "baseline" and row["eligible"]]
    recommendation = _best([selected, *baseline_table])
    if progress:
        print("Forecasting the validation, test, and forward windows", flush=True)
    forecasts, product_metrics, diagnostics, parameters = _forecast_published(
        frame,
        baseline_specs + [_spec_from_row(selected)],
        _spec_from_row(selected),
        detail_product_id,
        validation_origin,
        test_origin,
        horizon,
        scored_horizons,
        model_dir,
        progress,
    )
    test_dates = int(frame.loc[frame["split"].eq("test"), "date"].nunique())
    summary = {
        "target": "daily_demand in units for each product_id",
        "dataset_label": "synthetic rohiteng Amazon sales file, not a VEXTRO sales history",
        "horizon_days": horizon,
        "horizons": list(scored_horizons),
        "components": list(COMPONENTS),
        "candidate_policy": _candidate_policy(),
        "external_regressors": _external_audit(source_columns if source_columns is not None else [str(column) for column in frame.columns]),
        "selection": {
            "metric": _selection_metric_text(scored_horizons),
            "fit_rows": "train",
            "scored_rows": "validation",
            "origin_date": str(validation_origin.date()),
            "first_forecast_date": str((validation_origin + pd.Timedelta(1, unit="D")).date()),
            "nonseasonal_and_baselines": first_table,
            "seasonal_extensions": seasonal_table,
            "residual_gate": extension["gate"],
            "selected_sarima": selected,
            "best_baseline": _best(baseline_table),
            "recommended_model": recommendation["name"],
            "validation_margin": _margin(recommendation, [selected, *baseline_table]),
        },
        "test": {
            "fit_rows": "train+validation",
            "origin_date": str(test_origin.date()),
            "first_forecast_date": str((test_origin + pd.Timedelta(1, unit="D")).date()),
            "last_forecast_date": str((test_origin + pd.Timedelta(int(horizon), unit="D")).date()),
            "available_test_days": test_dates,
            "scored_days": horizon,
            "models": _window_summary(product_metrics.loc[product_metrics["window"].eq("test")], scored_horizons),
            "market": _market_summary(forecasts, scored_horizons),
            "negative_raw_forecasts": int((forecasts.loc[forecasts["window"].eq("test"), "forecast_raw"] < 0).sum()),
        },
        "forward": {
            "fit_rows": "all observed product-days",
            "note": (
                "The saved model is fit through each product's last observed day, "
                "so it can forecast beyond the sample. The test metrics come from "
                "the separate fit that stopped on the last validation day."
            ),
            "horizon_days": horizon,
            "saved_model": selected["name"],
            "products": int(frame["product_id"].nunique()),
        },
        "parameters": parameters,
        "detail_product": diagnostics["summary"],
        "formulas": {
            "mae": "Mean absolute error, in units.",
            "rmse": "Square root of the mean squared error, in units. The reported RMSE pools every product-day.",
            "mape": "Mean of 100 * |actual - forecast| / actual on days whose actual demand is above zero. A zero actual makes the percentage undefined, so those days are left out.",
            "smape": "Mean of 200 * |actual - forecast| / (|actual| + |forecast|). A day on which both values are zero contributes zero.",
            "scored_forecast": "Metrics use the forecast after negative values are set to zero. The raw value is retained in forecast_raw.",
        },
        "elapsed_seconds": round(time.perf_counter() - started, 3),
    }
    return {
        "summary": summary,
        "forecasts": forecasts,
        "product_metrics": product_metrics,
        "diagnostics_series": diagnostics["series"],
    }


def forecast_saved_model(model_path: Path, horizon: int) -> pd.DataFrame:
    """Forecast the next days from a saved SARIMA file."""

    if horizon <= 0:
        raise ValueError("The horizon must be a positive number of days.")
    result = SARIMAXResults.load(model_path)
    forecast = result.get_forecast(horizon)
    mean = np.asarray(forecast.predicted_mean, dtype=float)
    bounds = np.asarray(forecast.conf_int(alpha=0.2), dtype=float)
    dates = result.model.data.dates
    origin = pd.Timestamp(dates[-1])
    future = pd.date_range(origin + pd.Timedelta(1, unit="D"), periods=horizon, freq="D")
    return pd.DataFrame(
        {
            "date": future.strftime("%Y-%m-%d"),
            "horizon_day": np.arange(1, horizon + 1),
            "forecast_raw": mean,
            "forecast": np.maximum(mean, 0),
            "forecast_units": np.rint(np.maximum(mean, 0)).astype(int),
            "lower_80": bounds[:, 0],
            "upper_80": bounds[:, 1],
        }
    )


def _prepare_panel(panel: pd.DataFrame) -> pd.DataFrame:
    required = {"product_id", "product_name", "date", "daily_demand", "split"}
    missing = required - set(panel.columns)
    if missing:
        raise ValueError("The demand panel is missing: " + ", ".join(sorted(missing)))
    frame = panel.copy()
    frame["date"] = pd.to_datetime(frame["date"])
    frame["daily_demand"] = pd.to_numeric(frame["daily_demand"])
    if frame["daily_demand"].isna().any() or frame["date"].isna().any():
        raise ValueError("The demand panel has a missing date or demand value.")
    return frame.sort_values(["product_id", "date"], kind="mergesort").reset_index(drop=True)


def _detail_product(frame: pd.DataFrame, requested: str | None) -> str:
    if requested is not None:
        return requested
    if frame["product_id"].eq("P00001").any():
        return "P00001"
    return str(frame["product_id"].iloc[0])


def _shared_origin(frame: pd.DataFrame, history_splits: tuple[str, ...], actual_split: str) -> pd.Timestamp:
    origins: list[pd.Timestamp] = []
    for _, product in frame.groupby("product_id", sort=True):
        history = product.loc[product["split"].isin(history_splits), "date"]
        actual = product.loc[product["split"].eq(actual_split), "date"]
        if history.empty or actual.empty:
            raise ValueError("Every product needs both history and a scored window.")
        origin = pd.Timestamp(history.max())
        if pd.Timestamp(actual.min()) != origin + pd.Timedelta(1, unit="D"):
            raise ValueError("A product's scored window does not start the day after its history.")
        origins.append(origin)
    if len(set(origins)) != 1:
        raise ValueError("The products do not share one forecast origin.")
    return origins[0]


def _baseline_specs(periods: tuple[int, ...]) -> list[dict[str, object]]:
    specs = [
        {"name": "naive", "kind": "baseline", "method": "naive"},
        {"name": "historical_mean", "kind": "baseline", "method": "historical_mean"},
    ]
    for period in periods:
        specs.append(
            {
                "name": f"seasonal_naive_{int(period)}",
                "kind": "baseline",
                "method": "seasonal_naive",
                "period": int(period),
            }
        )
    return specs


def _nonseasonal_specs(orders: tuple[tuple[int, int, int], ...]) -> list[dict[str, object]]:
    specs = []
    for order in orders:
        trends = ("c",) if order[1] == 0 else ("n", "c")
        for trend in trends:
            specs.append(_sarima_spec(order, (0, 0, 0, 0), trend))
    return specs


def _seasonal_specs(
    parent: dict[str, object],
    seasonal_orders: tuple[tuple[int, int, int, int], ...],
) -> list[dict[str, object]]:
    specs = []
    order = tuple(int(value) for value in parent["order"])
    for seasonal_order in seasonal_orders:
        total_difference = order[1] + int(seasonal_order[1])
        if total_difference == 0:
            trend = "c"
        elif int(seasonal_order[1]) == 0:
            trend = str(parent["trend"])
        else:
            trend = "n"
        specs.append(_sarima_spec(order, seasonal_order, trend))
    return specs


def _sarima_spec(
    order: tuple[int, int, int],
    seasonal_order: tuple[int, int, int, int],
    trend: str,
) -> dict[str, object]:
    order_tuple = tuple(int(value) for value in order)
    seasonal_tuple = tuple(int(value) for value in seasonal_order)
    return {
        "name": f"sarima_{order_tuple}x{seasonal_tuple}_trend_{trend}",
        "kind": "sarima",
        "order": order_tuple,
        "seasonal_order": seasonal_tuple,
        "trend": trend,
    }


def _spec_from_row(row: dict[str, object]) -> dict[str, object]:
    if row["kind"] != "sarima":
        spec: dict[str, object] = {"name": row["name"], "kind": "baseline", "method": row["method"]}
        if row.get("period") is not None:
            spec["period"] = int(row["period"])
        return spec
    return _sarima_spec(tuple(row["order"]), tuple(row["seasonal_order"]), str(row["trend"]))


def _score_models(
    frame: pd.DataFrame,
    specs: list[dict[str, object]],
    history_splits: tuple[str, ...],
    actual_split: str,
    origin: pd.Timestamp,
    horizon: int,
    horizons: tuple[int, ...],
    progress: bool,
) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    for spec in specs:
        if progress:
            print(spec["name"], flush=True)
        for product_id, product in frame.groupby("product_id", sort=True):
            try:
                history = _history(product, history_splits)
                actual = _actual(product, actual_split, origin, horizon)
                raw, _, _, _ = _forecast_from_history(history, spec, horizon)
                clipped = np.maximum(raw, 0)
            except Exception as exc:
                records.append({"model": spec["name"], "kind": spec["kind"], "product_id": str(product_id), "error": str(exc)})
                continue
            for scored in horizons:
                metrics = _metric_values(actual[:scored], clipped[:scored])
                records.append(
                    {
                        "model": spec["name"],
                        "kind": spec["kind"],
                        "product_id": str(product_id),
                        "horizon": int(scored),
                        "negative_days": int((raw[:scored] < 0).sum()),
                        **metrics,
                    }
                )
    return records


def _history(product: pd.DataFrame, splits: tuple[str, ...]) -> pd.Series:
    part = product.loc[product["split"].isin(splits)].sort_values("date")
    series = pd.Series(
        part["daily_demand"].to_numpy(dtype=float),
        index=pd.DatetimeIndex(part["date"]),
        name="daily_demand",
    )
    series = series.asfreq("D")
    if series.empty or series.isna().any():
        raise ValueError("The history has a missing day.")
    return series


def _actual(product: pd.DataFrame, split: str, origin: pd.Timestamp, horizon: int) -> np.ndarray:
    index = pd.date_range(origin + pd.Timedelta(1, unit="D"), periods=horizon, freq="D")
    values = product.loc[product["split"].eq(split)].set_index("date")["daily_demand"]
    actual = values.reindex(index)
    if actual.isna().any():
        raise ValueError("The scored window is missing a day.")
    return actual.to_numpy(dtype=float)


def _forecast_from_history(
    history: pd.Series,
    spec: dict[str, object],
    horizon: int,
    maxiter: int = 200,
) -> tuple[np.ndarray, np.ndarray | None, np.ndarray | None, SARIMAXResults | None]:
    method = spec.get("method")
    if method == "naive":
        return np.repeat(float(history.iloc[-1]), horizon), None, None, None
    if method == "historical_mean":
        return np.repeat(float(history.mean()), horizon), None, None, None
    if method == "seasonal_naive":
        period = int(spec["period"])
        if len(history) < period:
            raise ValueError(f"The history has fewer than {period} days.")
        values = [float(history.iloc[-period + (step % period)]) for step in range(horizon)]
        return np.asarray(values, dtype=float), None, None, None
    result = _fit(history, spec, maxiter)
    forecast = result.get_forecast(horizon)
    raw = np.asarray(forecast.predicted_mean, dtype=float)
    bounds = np.asarray(forecast.conf_int(alpha=0.2), dtype=float)
    if not np.isfinite(raw).all():
        raise ValueError("The SARIMA forecast was not finite.")
    return raw, bounds[:, 0], bounds[:, 1], result


def _fit(history: pd.Series, spec: dict[str, object], maxiter: int) -> SARIMAXResults:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        result = SARIMAX(
            history,
            order=tuple(spec["order"]),
            seasonal_order=tuple(spec["seasonal_order"]),
            trend=str(spec["trend"]),
            enforce_stationarity=True,
            enforce_invertibility=True,
        ).fit(disp=False, maxiter=maxiter)
    return result


def _metric_values(actual: np.ndarray, predicted: np.ndarray) -> dict[str, float | int | None]:
    actual = np.asarray(actual, dtype=float)
    predicted = np.asarray(predicted, dtype=float)
    error = predicted - actual
    absolute = np.abs(error)
    positive = actual > 0
    denominator = np.abs(actual) + np.abs(predicted)
    smape_terms = np.zeros(actual.shape, dtype=float)
    usable = denominator > 0
    smape_terms[usable] = 200.0 * absolute[usable] / denominator[usable]
    mape = None
    mape_sum = 0.0
    if int(positive.sum()):
        percentage = np.abs(error[positive] / actual[positive]) * 100.0
        mape = float(np.mean(percentage))
        mape_sum = float(np.sum(percentage))
    return {
        "mae": float(np.mean(absolute)),
        "rmse": float(np.sqrt(np.mean(np.square(error)))),
        "mape": mape,
        "smape": float(np.mean(smape_terms)),
        "product_days": int(actual.size),
        "positive_days": int(positive.sum()),
        "zero_actual_days": int(np.sum(actual == 0)),
        "absolute_error_sum": float(np.sum(absolute)),
        "squared_error_sum": float(np.sum(np.square(error))),
        "smape_sum": float(np.sum(smape_terms)),
        "mape_sum": mape_sum,
    }


def _aggregate(
    records: list[dict[str, object]],
    horizons: tuple[int, ...],
    n_products: int,
    specs: list[dict[str, object]],
) -> list[dict[str, object]]:
    rows = []
    for spec in specs:
        model_rows = [row for row in records if row.get("model") == spec["name"]]
        failures = [row for row in model_rows if "error" in row]
        scored = [row for row in model_rows if "mae" in row]
        counts = []
        mae_by_horizon: dict[str, float] = {}
        for horizon in horizons:
            part = [row for row in scored if row["horizon"] == horizon]
            counts.append(len(part))
            if part:
                mae_by_horizon[str(horizon)] = float(np.mean([float(row["mae"]) for row in part]))
        eligible = len(failures) == 0 and counts == [n_products] * len(horizons)
        score = float(np.mean(list(mae_by_horizon.values()))) if mae_by_horizon else None
        rows.append(
            {
                "name": spec["name"],
                "kind": spec["kind"],
                "method": spec.get("method"),
                "order": list(spec["order"]) if "order" in spec else None,
                "seasonal_order": list(spec["seasonal_order"]) if "seasonal_order" in spec else None,
                "trend": spec.get("trend"),
                "period": spec.get("period"),
                "selection_score": None if score is None else round(score, 6),
                "mae_by_horizon": {key: round(value, 6) for key, value in mae_by_horizon.items()},
                "products_scored": min(counts) if counts else 0,
                "products_failed": len(failures),
                "eligible": eligible,
                "failure_examples": [str(row["error"]) for row in failures[:3]],
            }
        )
    rows.sort(key=lambda row: (row["selection_score"] is None, row["selection_score"] if row["selection_score"] is not None else 0, row["name"]))
    return rows


def _rows_of_kind(rows: list[dict[str, object]], kind: str) -> list[dict[str, object]]:
    return [row for row in rows if row["kind"] == kind]


def _best(rows: list[dict[str, object]]) -> dict[str, object]:
    eligible = [row for row in rows if row.get("eligible") and row.get("selection_score") is not None]
    if not eligible:
        raise RuntimeError("No eligible forecast model was fit.")
    return min(eligible, key=lambda row: (float(row["selection_score"]), str(row["name"])))


def _margin(winner: dict[str, object], rows: list[dict[str, object]]) -> float | None:
    scores = [
        float(row["selection_score"])
        for row in rows
        if row.get("eligible") and row.get("selection_score") is not None and row["name"] != winner["name"]
    ]
    if not scores:
        return None
    return round(min(scores) - float(winner["selection_score"]), 6)


def _residual_extension(
    frame: pd.DataFrame,
    selected: dict[str, object],
    origin: pd.Timestamp,
    horizon: int,
    horizons: tuple[int, ...],
    enabled: bool,
    progress: bool,
) -> dict[str, object]:
    gate: dict[str, object] = {"applied": enabled, "threshold": RESIDUAL_ACF_GATE, "accepted": False}
    if not enabled:
        return {"selected": None, "gate": gate}
    if progress:
        print("Checking residual autocorrelation at lag 2", flush=True)
    absolute_acf = []
    for _, product in frame.groupby("product_id", sort=True):
        history = _history(product, ("train",))
        result = _fit(history, _spec_from_row(selected), 200)
        residuals = pd.Series(result.resid).dropna()
        if len(residuals) < 8 or float(residuals.std()) == 0:
            continue
        value = float(acf(residuals, nlags=2, fft=True)[2])
        if np.isfinite(value):
            absolute_acf.append(abs(value))
    mean_abs = float(np.mean(absolute_acf)) if absolute_acf else 0.0
    gate["mean_abs_acf_lag2"] = round(mean_abs, 6)
    if mean_abs <= RESIDUAL_ACF_GATE or int(selected["order"][0]) >= 2:
        return {"selected": None, "gate": gate}
    order = (int(selected["order"][0]) + 1, int(selected["order"][1]), int(selected["order"][2]))
    extra = _sarima_spec(order, tuple(selected["seasonal_order"]), str(selected["trend"]))
    gate["added_order"] = extra["name"]
    scored = _score_models(frame, [extra], ("train",), "validation", origin, horizon, horizons, progress)
    table = _aggregate(scored, horizons, int(frame["product_id"].nunique()), [extra])
    gate["extension_score"] = table[0]["selection_score"]
    if table[0]["eligible"] and float(table[0]["selection_score"]) < float(selected["selection_score"]):
        gate["accepted"] = True
        return {"selected": table[0], "gate": gate}
    return {"selected": None, "gate": gate}


def _forecast_published(
    frame: pd.DataFrame,
    specs: list[dict[str, object]],
    saved_spec: dict[str, object],
    detail_product_id: str,
    validation_origin: pd.Timestamp,
    test_origin: pd.Timestamp,
    horizon: int,
    horizons: tuple[int, ...],
    model_dir: Path | None,
    progress: bool,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, object], list[dict[str, object]]]:
    names = frame.groupby("product_id")["product_name"].first().to_dict()
    forecast_rows: list[dict[str, object]] = []
    metric_rows: list[dict[str, object]] = []
    parameters: list[dict[str, object]] = []
    diagnostics_series: dict[str, object] = {}
    if model_dir is not None:
        model_dir.mkdir(parents=True, exist_ok=True)
    windows = (
        ("validation", ("train",), validation_origin, True),
        ("test", ("train", "validation"), test_origin, True),
        ("forward", ("train", "validation", "test"), None, False),
    )
    for spec in specs:
        if progress:
            print(f"publishing {spec['name']}", flush=True)
        for product_id, product in frame.groupby("product_id", sort=True):
            product_key = str(product_id)
            for window, splits, shared_origin, has_actual in windows:
                history = _history(product, splits)
                origin = shared_origin if shared_origin is not None else pd.Timestamp(history.index.max())
                raw, lower, upper, result = _forecast_from_history(history, spec, horizon)
                clipped = np.maximum(raw, 0)
                actual = _actual(product, window, origin, horizon) if has_actual else None
                dates = pd.date_range(origin + pd.Timedelta(1, unit="D"), periods=horizon, freq="D")
                for step, day in enumerate(dates):
                    forecast_rows.append(
                        {
                            "product_id": product_key,
                            "product_name": names[product_id],
                            "window": window,
                            "model": spec["name"],
                            "origin_date": str(origin.date()),
                            "date": str(day.date()),
                            "horizon_day": step + 1,
                            "actual": None if actual is None else float(actual[step]),
                            "forecast_raw": float(raw[step]),
                            "forecast": float(clipped[step]),
                            "forecast_units": int(np.rint(clipped[step])),
                            "lower_80": None if lower is None else float(lower[step]),
                            "upper_80": None if upper is None else float(upper[step]),
                        }
                    )
                if actual is not None:
                    for scored in horizons:
                        metric_rows.append(
                            {
                                "product_id": product_key,
                                "product_name": names[product_id],
                                "window": window,
                                "model": spec["name"],
                                "horizon": int(scored),
                                "negative_days": int((raw[:scored] < 0).sum()),
                                **_metric_values(actual[:scored], clipped[:scored]),
                            }
                        )
                if window == "forward" and spec["name"] == saved_spec["name"] and result is not None:
                    parameters.append(_parameter_row(product_key, result))
                    if model_dir is not None:
                        result.save(str(model_dir / f"{product_key}.pkl"))
                if window == "test" and spec["name"] == saved_spec["name"] and product_key == detail_product_id and result is not None:
                    diagnostics_series = _diagnostic_series(product_key, str(names[product_id]), result)
    if "summary" not in diagnostics_series:
        raise RuntimeError("The detail product did not produce residual diagnostics.")
    return pd.DataFrame(forecast_rows), pd.DataFrame(metric_rows), diagnostics_series, parameters


def _parameter_row(product_id: str, result: SARIMAXResults) -> dict[str, object]:
    info = getattr(result, "mle_retvals", None)
    converged = True
    if isinstance(info, dict) and "converged" in info:
        converged = bool(info["converged"])
    return {
        "product_id": product_id,
        "converged": converged,
        "aic": round(float(result.aic), 6),
        "bic": round(float(result.bic), 6),
        "params": {str(key): round(float(value), 6) for key, value in result.params.items()},
    }


def _diagnostic_series(product_id: str, product_name: str, result: SARIMAXResults) -> dict[str, object]:
    residuals = pd.Series(result.resid, index=result.fittedvalues.index).dropna()
    fitted = pd.Series(result.fittedvalues, index=result.fittedvalues.index).dropna()
    acf_values = {}
    if len(residuals) > 8 and float(residuals.std()) > 0:
        lags = min(30, len(residuals) // 2)
        values = acf(residuals, nlags=lags, fft=True)
        for lag in (1, 2, 7, 30):
            if lag <= lags:
                acf_values[str(lag)] = round(float(values[lag]), 6)
    return {
        "summary": {
            "product_id": product_id,
            "product_name": product_name,
            "residual_mean": round(float(residuals.mean()), 6) if len(residuals) else None,
            "residual_acf": acf_values,
            "fit_rows": "train+validation",
        },
        "series": {"residuals": residuals, "fitted": fitted},
    }


def _window_summary(metrics: pd.DataFrame, horizons: tuple[int, ...]) -> list[dict[str, object]]:
    rows = []
    if metrics.empty:
        return rows
    for name, group in metrics.groupby("model", sort=False):
        by_horizon = {}
        for horizon in horizons:
            part = group.loc[group["horizon"].eq(horizon)]
            days = int(part["product_days"].sum())
            positive = int(part["positive_days"].sum())
            by_horizon[str(horizon)] = {
                "mae": round(float(part["absolute_error_sum"].sum() / days), 6),
                "rmse": round(float(np.sqrt(part["squared_error_sum"].sum() / days)), 6),
                "mape": None if positive == 0 else round(float(part["mape_sum"].sum() / positive), 6),
                "smape": round(float(part["smape_sum"].sum() / days), 6),
                "products": int(len(part)),
                "product_days": days,
                "zero_actual_fraction": round(float(part["zero_actual_days"].sum() / days), 6),
            }
        rows.append({"name": str(name), "by_horizon": by_horizon})
    return rows


def _market_summary(forecasts: pd.DataFrame, horizons: tuple[int, ...]) -> list[dict[str, object]]:
    test = forecasts.loc[forecasts["window"].eq("test")].copy()
    if test.empty:
        return []
    rows = []
    for name, group in test.groupby("model", sort=False):
        daily = (
            group.groupby("date", as_index=False)
            .agg(actual=("actual", "sum"), forecast=("forecast", "sum"))
            .sort_values("date")
        )
        by_horizon = {}
        for horizon in horizons:
            part = daily.iloc[:horizon]
            metrics = _metric_values(part["actual"].to_numpy(dtype=float), part["forecast"].to_numpy(dtype=float))
            by_horizon[str(horizon)] = {
                "mae": round(float(metrics["mae"]), 6),
                "rmse": round(float(metrics["rmse"]), 6),
                "mape": None if metrics["mape"] is None else round(float(metrics["mape"]), 6),
                "smape": round(float(metrics["smape"]), 6),
            }
        rows.append({"name": str(name), "by_horizon": by_horizon})
    return rows


def _configuration(summary: dict[str, object]) -> dict[str, object]:
    selected = summary["selection"]["selected_sarima"]
    return {
        "model_version": "demand-sarima-v1",
        "target": summary["target"],
        "dataset_label": summary["dataset_label"],
        "selected_sarima": {
            "name": selected["name"],
            "order": selected["order"],
            "seasonal_order": selected["seasonal_order"],
            "trend": selected["trend"],
            "selection_score": selected["selection_score"],
        },
        "recommended_model": summary["selection"]["recommended_model"],
        "best_baseline": summary["selection"]["best_baseline"]["name"],
        "validation_origin": summary["selection"]["origin_date"],
        "test_origin": summary["test"]["origin_date"],
        "horizon_days": summary["horizon_days"],
        "horizons": summary["horizons"],
        "candidate_policy": summary["candidate_policy"],
        "external_regressors": summary["external_regressors"],
        "saved_fit": summary["forward"]["note"],
        "parameters": summary["parameters"],
    }


def _external_audit(columns: list[str]) -> dict[str, object]:
    present = set(columns)
    invoice = [name for name in ("Discount", "Tax", "ShippingCost", "TotalAmount", "UnitPrice") if name in present]
    wanted = ("temperature", "rainfall", "holiday", "holidays", "promotion", "promotions")
    lowered = {column.lower(): column for column in columns}
    found = [lowered[name] for name in wanted if name in lowered]
    geography = None
    if INSPECTION_JSON.is_file():
        inspection = json.loads(INSPECTION_JSON.read_text(encoding="utf-8"))
        geography = inspection.get("geography", {}).get("countries_per_city")
    return {
        "sarimax_fit": False,
        "aligned_external_regressors": found,
        "invoice_fields_present_but_not_used": invoice,
        "countries_per_city": geography,
        "reason": (
            "Temperature, rainfall, holiday, and promotion columns are not in the sales file. "
            "Discount, tax, shipping, unit price, and total amount belong to the observed order, and their future values are not known on the forecast date. "
            "The inspection found that every city is paired with all five countries, so a weather or holiday series has no single place to join. "
            "The weekly cycle is tested with the seasonal SARIMA terms and the seasonal naive baselines."
        ),
    }


def _candidate_policy() -> str:
    yearly = "unavailable"
    if PREPARATION_JSON.is_file():
        report = json.loads(PREPARATION_JSON.read_text(encoding="utf-8"))
        value = report.get("seasonality", {}).get("autocorrelation", {}).get("365")
        if value is not None:
            yearly = str(value)
    return (
        "Nonseasonal candidates use autoregressive and moving-average orders of 0 or 1, and differencing of 0 or 1. "
        "A model with no differencing includes a constant level. A differenced model is fit once without drift and once with a constant drift. "
        "Weekly seasonal terms of order 0 or 1 are then added to the nonseasonal specification with the best validation score. Their period is 7 days. "
        f"A SARIMA period of 365 is not fit. The prepared market series has lag-365 autocorrelation {yearly}. "
        "The yearly comparison is the seasonal naive baseline, which repeats the demand from 365 days earlier. "
        "If the mean absolute training residual autocorrelation at lag 2 exceeds 0.1, one additional autoregressive term is scored on validation before the test window is opened. "
        "The selection score averages the horizon MAEs for each product, then averages across products. The test window is not used to choose the order."
    )


def _selection_metric_text(horizons: tuple[int, ...]) -> str:
    labels = ", ".join(str(horizon) for horizon in horizons)
    return f"Mean across products of the mean MAE at horizons {labels}."


def _default_horizons(horizon: int) -> tuple[int, ...]:
    chosen = [value for value in (7, 14, 30) if value <= horizon]
    if horizon not in chosen:
        chosen.append(horizon)
    return tuple(sorted(chosen))


def _save_figures(panel: pd.DataFrame, result: dict[str, object], figure_dir: Path) -> list[Path]:
    summary = result["summary"]
    forecasts = result["forecasts"]
    series = result["diagnostics_series"]
    detail = summary["detail_product"]
    paths = [
        _plot_validation(summary, figure_dir / "demand_forecast_validation.png"),
        _plot_test_comparison(summary, figure_dir / "demand_forecast_comparison.png"),
        _plot_actual_vs_predicted(forecasts, detail, figure_dir / "demand_forecast_actual_vs_predicted.png"),
        _plot_forward(panel, forecasts, detail, figure_dir / "demand_forecast_forward.png"),
        _plot_trend(panel, forecasts, detail, figure_dir / "demand_forecast_trend.png"),
        _plot_seasonal(panel, series, summary, figure_dir / "demand_forecast_seasonal.png"),
        _plot_residuals(series, detail, figure_dir / "demand_forecast_residuals.png"),
    ]
    return paths


def _plot_validation(summary: dict[str, object], path: Path) -> Path:
    rows = [
        row
        for row in summary["selection"]["nonseasonal_and_baselines"] + summary["selection"]["seasonal_extensions"]
        if row["eligible"]
    ]
    unique: dict[str, dict[str, object]] = {}
    for row in rows:
        unique[str(row["name"])] = row
    ordered = sorted(unique.values(), key=lambda row: float(row["selection_score"]))
    figure, axis = plt.subplots(figsize=(10, 7))
    labels = [_short_name(str(row["name"])) for row in ordered]
    axis.barh(labels, [float(row["selection_score"]) for row in ordered], color="#1f4e79")
    axis.invert_yaxis()
    axis.set_xlabel("Validation MAE (units)")
    axis.set_title("Validation score used to choose the model")
    figure.tight_layout()
    figure.savefig(path, dpi=120)
    plt.close(figure)
    return path


def _plot_test_comparison(summary: dict[str, object], path: Path) -> Path:
    models = summary["test"]["models"]
    horizons = [str(horizon) for horizon in summary["horizons"]]
    figure, axis = plt.subplots(figsize=(11, 4.5))
    positions = np.arange(len(models))
    width = 0.24
    for offset, horizon in enumerate(horizons):
        values = [float(model["by_horizon"][horizon]["mae"]) for model in models]
        axis.bar(positions + (offset - 1) * width, values, width=width, label=f"{horizon} days")
    axis.set_xticks(positions)
    axis.set_xticklabels([_short_name(str(model["name"])) for model in models], rotation=25, ha="right")
    axis.set_ylabel("MAE (units)")
    axis.set_title(f"Test MAE from {summary['test']['first_forecast_date']}")
    axis.legend(frameon=False, title="Horizon")
    figure.tight_layout()
    figure.savefig(path, dpi=120)
    plt.close(figure)
    return path


def _plot_actual_vs_predicted(forecasts: pd.DataFrame, detail: dict[str, object], path: Path) -> Path:
    subset = forecasts.loc[
        forecasts["product_id"].eq(detail["product_id"]) & forecasts["window"].eq("test")
    ].copy()
    subset["date"] = pd.to_datetime(subset["date"])
    figure, axis = plt.subplots(figsize=(11, 4.5))
    actual = subset.loc[subset["model"].eq(subset["model"].iloc[0])]
    axis.plot(actual["date"], actual["actual"], color=COLORS["actual"], linewidth=1.6, label="Actual")
    for name, group in subset.groupby("model", sort=False):
        axis.plot(group["date"], group["forecast"], linewidth=1.2, label=_short_name(str(name)), color=_model_color(str(name)))
    axis.set_ylabel("Units")
    axis.set_title(f"Actual and forecast demand, {detail['product_name']}")
    axis.legend(frameon=False, ncol=2)
    figure.tight_layout()
    figure.savefig(path, dpi=120)
    plt.close(figure)
    return path


def _plot_forward(panel: pd.DataFrame, forecasts: pd.DataFrame, detail: dict[str, object], path: Path) -> Path:
    history = panel.loc[panel["product_id"].eq(detail["product_id"])].sort_values("date").tail(90)
    forward = forecasts.loc[
        forecasts["product_id"].eq(detail["product_id"])
        & forecasts["window"].eq("forward")
        & forecasts["model"].eq(_saved_model_name(forecasts, detail["product_id"]))
    ].copy()
    forward["date"] = pd.to_datetime(forward["date"])
    figure, axis = plt.subplots(figsize=(11, 4.5))
    axis.plot(history["date"], history["daily_demand"], color=COLORS["actual"], linewidth=1.1, label="Actual")
    axis.plot(forward["date"], forward["forecast"], color=COLORS["sarima"], linewidth=1.6, label="Forecast")
    if forward["lower_80"].notna().any():
        axis.fill_between(forward["date"], forward["lower_80"], forward["upper_80"], color="#c47b2b", alpha=0.2, label="80% interval")
    axis.set_ylabel("Units")
    axis.set_title(f"Next {len(forward)} days, {detail['product_name']}")
    axis.legend(frameon=False)
    figure.tight_layout()
    figure.savefig(path, dpi=120)
    plt.close(figure)
    return path


def _plot_trend(panel: pd.DataFrame, forecasts: pd.DataFrame, detail: dict[str, object], path: Path) -> Path:
    history = panel.loc[panel["product_id"].eq(detail["product_id"])].sort_values("date")
    trailing = history["daily_demand"].rolling(30, min_periods=30).mean()
    forward = forecasts.loc[
        forecasts["product_id"].eq(detail["product_id"])
        & forecasts["window"].eq("forward")
        & forecasts["model"].eq(_saved_model_name(forecasts, detail["product_id"]))
    ].copy()
    forward["date"] = pd.to_datetime(forward["date"])
    figure, axis = plt.subplots(figsize=(11, 4.5))
    axis.plot(history["date"], history["daily_demand"], color="#9bb7d4", linewidth=0.7, label="Daily demand")
    axis.plot(history["date"], trailing, color=COLORS["actual"], linewidth=1.4, label="Trailing 30-day mean")
    axis.plot(forward["date"], forward["forecast"], color=COLORS["sarima"], linewidth=1.6, label="Forecast")
    axis.set_ylabel("Units")
    axis.set_title(f"Demand level, {detail['product_name']}")
    axis.legend(frameon=False)
    figure.tight_layout()
    figure.savefig(path, dpi=120)
    plt.close(figure)
    return path


def _plot_seasonal(
    panel: pd.DataFrame,
    series: dict[str, pd.Series],
    summary: dict[str, object],
    path: Path,
) -> Path:
    detail = summary["detail_product"]
    origin = pd.Timestamp(summary["test"]["origin_date"])
    actual = panel.loc[panel["product_id"].eq(detail["product_id"]) & panel["date"].le(origin)]
    actual_means = actual.groupby(actual["date"].dt.dayofweek)["daily_demand"].mean()
    fitted = series["fitted"]
    fitted_means = fitted.groupby(fitted.index.dayofweek).mean()
    positions = np.arange(7)
    figure, axis = plt.subplots(figsize=(9, 4))
    axis.bar(positions - 0.18, [float(actual_means.get(day, np.nan)) for day in positions], width=0.36, color=COLORS["actual"], label="Actual before the test window")
    axis.bar(positions + 0.18, [float(fitted_means.get(day, np.nan)) for day in positions], width=0.36, color=COLORS["sarima"], label="Fitted values")
    axis.set_xticks(positions)
    axis.set_xticklabels([day[:3] for day in WEEKDAYS])
    axis.set_ylabel("Units per day")
    axis.set_title(f"Weekday means, {detail['product_name']}")
    axis.legend(frameon=False)
    figure.tight_layout()
    figure.savefig(path, dpi=120)
    plt.close(figure)
    return path


def _plot_residuals(series: dict[str, pd.Series], detail: dict[str, object], path: Path) -> Path:
    residuals = series["residuals"]
    figure, axes = plt.subplots(1, 3, figsize=(12, 4))
    axes[0].plot(residuals.index, residuals.to_numpy(), color=COLORS["actual"], linewidth=0.7)
    axes[0].axhline(0, color="#888888", linewidth=0.8)
    axes[0].set_title("Residuals")
    axes[0].set_ylabel("Units")
    axes[1].hist(residuals.to_numpy(), bins=20, color=COLORS["actual"])
    axes[1].set_title("Residual distribution")
    axes[1].set_xlabel("Units")
    lags = min(30, max(len(residuals) // 2, 1))
    if len(residuals) > 8 and float(residuals.std()) > 0:
        values = acf(residuals, nlags=lags, fft=True)
        positions = np.arange(lags + 1)
        axes[2].vlines(positions, 0, values, color="#1f4e79")
        axes[2].plot(positions, values, "o", color="#1f4e79", markersize=3)
    axes[2].set_title("Residual autocorrelation")
    axes[2].set_xlabel("Lag in days")
    figure.suptitle(f"{detail['product_name']}, fit through the last validation day")
    figure.tight_layout()
    figure.savefig(path, dpi=120)
    plt.close(figure)
    return path


def _saved_model_name(forecasts: pd.DataFrame, product_id: str) -> str:
    forward = forecasts.loc[forecasts["window"].eq("forward") & forecasts["product_id"].eq(product_id)]
    sarima = forward.loc[forward["model"].astype(str).str.startswith("sarima_"), "model"]
    return str(sarima.iloc[0])


def _short_name(name: str) -> str:
    return name.replace("sarima_", "").replace("_trend_", " ")


def _model_color(name: str) -> str:
    if name in COLORS:
        return COLORS[name]
    if name.startswith("seasonal_naive"):
        return COLORS["seasonal_naive_7"]
    if name.startswith("sarima_"):
        return COLORS["sarima"]
    return "#1f4e79"


if __name__ == "__main__":
    report = run_demand_forecast()
    print(report["selection"]["recommended_model"])
    print(report["selection"]["selected_sarima"]["name"])
    print(json.dumps(report["test"]["models"], indent=2))
