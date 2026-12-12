"""Train the global LSTM and benchmark every price model on real retail data.

Data: UCI Online Retail II (CC BY 4.0), a UK online retailer, Dec 2009 to
Dec 2011, prices in GBP. A day's price is the most common unit price charged
that day. This is not Pakistani marketplace data: VEXTRO's own price history
is still too short to train or test a forecaster.

Leakage control: the LSTM only sees prices before the earliest date any
backtest window starts, and the backtest windows are the engine's own
(see ``engine.backtest_origins``).

Run from ``ml/``::

    python -m price_forecasting.benchmark --data <online_retail_ii.csv.gz>
"""

from __future__ import annotations

import argparse
import json
import os
import random
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from price_forecasting import engine
from price_forecasting.lstm import GlobalLstm, LstmConfig, make_windows
from price_forecasting.series import DailySeries, build_daily_series

ML_ROOT = Path(__file__).resolve().parents[1]
ARTIFACT_DIR = ML_ROOT / "artifacts" / "price_forecasting"
HORIZONS = (7, 14, 30)
HISTORY_DAYS = 365
FILL_DAYS = 14  # the shop closed for up to two weeks around Christmas
SEED = 42


def default_data_path() -> Path:
    root = os.environ.get("VEXTRO_ML_DATA")
    base = Path(root) if root else ML_ROOT / "datasets"
    return base / "online_retail_ii" / "online_retail_ii.csv.gz"


def daily_modal_prices(path: Path) -> pd.DataFrame:
    """One row per product and day: the most common unit price of that day."""

    frame = pd.read_csv(
        path,
        usecols=["StockCode", "Quantity", "InvoiceDate", "Price", "Country"],
        dtype={"StockCode": str},
    )
    frame = frame[(frame["Quantity"] > 0) & (frame["Price"] > 0) & (frame["Country"] == "United Kingdom")]
    # Product codes only: this drops postage, bank charges and manual adjustments.
    frame = frame[frame["StockCode"].str.fullmatch(r"\d{5}[A-Za-z]?")]
    frame = frame.assign(day=pd.to_datetime(frame["InvoiceDate"]).dt.date)
    counts = frame.groupby(["StockCode", "day", "Price"]).size().reset_index(name="n")
    counts = counts.sort_values(["StockCode", "day", "n", "Price"], ascending=[True, True, False, False])
    return counts.drop_duplicates(["StockCode", "day"])[["StockCode", "day", "Price"]]


def product_series(daily: pd.DataFrame) -> dict[str, DailySeries]:
    series = {}
    for code, group in daily.groupby("StockCode", sort=True):
        item = build_daily_series(zip(group["day"], group["Price"]), max_fill_days=FILL_DAYS)
        if item is not None:
            series[code] = item
    return series


def extend_to(item: DailySeries, end: date) -> DailySeries:
    """Carry the last price to ``end`` (the product did not sell on those days)."""

    extra = (end - item.end_date).days
    if extra <= 0:
        return item
    dates = item.dates + tuple(item.end_date + timedelta(days=i) for i in range(1, extra + 1))
    values = np.concatenate([item.values, np.repeat(item.values[-1], extra)])
    return DailySeries(dates, values, item.observed_days, item.filled_days + extra)


def last_days(item: DailySeries, days: int) -> DailySeries:
    if len(item) <= days:
        return item
    return DailySeries(item.dates[-days:], item.values[-days:], item.observed_days, item.filled_days)


def lstm_cutoff(end: date) -> date:
    """Earliest calendar day inside any backtest window."""

    start = end - timedelta(days=HISTORY_DAYS - 1)
    first = min(engine.backtest_origins(HISTORY_DAYS, h)[0][0] for h in HORIZONS)
    return start + timedelta(days=first)


def training_windows(series: dict[str, DailySeries], config: LstmConfig, cutoff: date, stride: int = 2):
    """(train, validation) windows whose last target day is before ``cutoff``."""

    stop_early_from = cutoff - timedelta(days=60)
    parts: dict[str, list[np.ndarray]] = {"x": [], "y": [], "vx": [], "vy": []}
    for item in series.values():
        keep = sum(1 for day in item.dates if day < cutoff)
        if keep < config.window + config.horizon:
            continue
        history, future, last_target = make_windows(item.values[:keep], config.window, config.horizon)
        last_dates = [item.dates[index] for index in last_target]
        train = np.array([day < stop_early_from for day in last_dates])
        validation = ~train
        parts["x"].append(history[train][::stride])
        parts["y"].append(future[train][::stride])
        parts["vx"].append(history[validation][::stride])
        parts["vy"].append(future[validation][::stride])
    stacked = {key: np.concatenate(value) for key, value in parts.items()}
    return (stacked["x"], stacked["y"]), (stacked["vx"], stacked["vy"])


def train_lstm(series: dict[str, DailySeries], cutoff: date, data_name: str, *, epochs: int) -> GlobalLstm:
    config = LstmConfig(max_epochs=epochs, seed=SEED)
    train, validation = training_windows(series, config, cutoff)
    print(f"LSTM: {len(train[0])} training and {len(validation[0])} early-stopping windows before {cutoff}", flush=True)
    model = GlobalLstm(config)
    model.fit(train, validation, verbose=True)
    model.save(
        ARTIFACT_DIR / "lstm",
        {
            "data": data_name,
            "data_licence": "CC BY 4.0",
            "prices_before": cutoff.isoformat(),
            "daily_price": "most common unit price of the day (GBP)",
        },
    )
    return model


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=default_data_path())
    parser.add_argument("--products", type=int, default=100)
    parser.add_argument("--epochs", type=int, default=40)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--reuse-lstm", action="store_true", help="keep the saved LSTM if its cutoff matches")
    arguments = parser.parse_args()

    import torch

    torch.set_num_threads(arguments.threads)
    started = time.perf_counter()
    series = product_series(daily_modal_prices(arguments.data))
    end = max(item.end_date for item in series.values())
    eligible = {
        code: extend_to(item, end)
        for code, item in series.items()
        if (end - item.end_date).days <= 7 and len(item) >= HISTORY_DAYS
    }
    chosen = sorted(random.Random(SEED).sample(sorted(eligible), min(arguments.products, len(eligible))))
    cutoff = lstm_cutoff(end)
    print(f"{len(series)} products, {len(eligible)} with {HISTORY_DAYS}+ recent days, benchmarking {len(chosen)}", flush=True)

    model = engine.load_lstm(ARTIFACT_DIR / "lstm") if arguments.reuse_lstm else None
    if model is None or model.metadata.get("prices_before") != cutoff.isoformat():
        model = train_lstm(series, cutoff, "UCI Online Retail II", epochs=arguments.epochs)
    else:
        print("reusing the saved LSTM", flush=True)
    benchmark = {code: last_days(eligible[code], HISTORY_DAYS) for code in chosen}

    results: dict[str, object] = {
        "data": "UCI Online Retail II (UK, GBP), most common unit price per product per day",
        "data_end": end.isoformat(),
        "products": len(chosen),
        "history_days": HISTORY_DAYS,
        "lstm_trained_on_prices_before": cutoff.isoformat(),
        "lstm_training": {
            key: value
            for key, value in (
                vars(model.report) if model.report else json.loads(
                    (ARTIFACT_DIR / "lstm" / "model.json").read_text(encoding="utf-8")
                )["training"]
            ).items()
            if key not in ("train_loss", "validation_loss")
        },
        "selection_rule": {
            "required_improvement": engine.REQUIRED_IMPROVEMENT,
            "required_certainty": engine.REQUIRED_CERTAINTY,
        },
        "horizons": {},
    }
    for horizon in HORIZONS:
        began = time.perf_counter()
        batch = engine.forecast_batch(benchmark, horizon=horizon, lstm=model)
        test_starts = [
            item.dates[engine.backtest_origins(len(item), horizon)[1][0]] for item in benchmark.values()
        ]
        results["horizons"][str(horizon)] = {
            "test_from": min(test_starts).isoformat(),
            "selected_model": batch.selected_model,
            "selection_reason": batch.selection_reason,
            "validation_relative_mae": batch.validation_relative_mae,
            "test": batch.pooled_test,
            "ensemble_weights": batch.ensemble_weights,
            "interval_80_coverage": batch.interval_coverage,
            "skipped": len(batch.skipped),
            "seconds": round(time.perf_counter() - began, 1),
        }
        print(f"horizon {horizon}: selected {batch.selected_model} in {time.perf_counter() - began:.0f}s", flush=True)
        for name, score in batch.pooled_test.items():
            print(
                f"  {name:22s} MAE {score['mae']:<8} RMSE {score['rmse']:<8} WAPE {score['wape']:<7} "
                f"relMAE {score['relative_mae']}  (validation {batch.validation_relative_mae.get(name)})",
                flush=True,
            )
        results["generated_at"] = datetime.now(timezone.utc).isoformat()
        results["seconds_total"] = round(time.perf_counter() - started, 1)
        (ARTIFACT_DIR / "benchmark_online_retail_ii.json").write_text(
            json.dumps(results, indent=2), encoding="utf-8"
        )
    print(f"done in {time.perf_counter() - started:.0f}s", flush=True)


if __name__ == "__main__":
    main()
