"""Measure the demand engine and its reorder points on real retail sales.

UCI Online Retail II (UK gift retailer, 2009-2011): daily units per product,
zero on days without a sale. 14-day windows on one calendar grid, so no method
sees the days it forecasts:

  validation  six windows that choose the policy
  test        the six windows after them, reported only

The policy has two parts: the margin by which another method must beat the
combined forecast to be used for a product (1 = never, no per-product
selection), and how the safety stock measures forecast error ("daily" or
"weekly" totals). At every window the engine's choice is emulated from the
windows before it, as the API does. The calendar flags are UK ones here (VEXTRO
has no Pakistani sales history); their value is the difference to the same model
without them. A stock simulation compares the order-up-to level of both safety
rules with the previous rule (all-history average and standard deviation); the
rule whose validation fill rate is closest to the target is used.

    python -m demand_forecasting.benchmark      (from the ml/ folder)
"""

from __future__ import annotations

import argparse
import json
import os
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from demand_forecasting import engine
from demand_forecasting.inventory import z_score

ML_ROOT = Path(__file__).resolve().parents[1]
ARTIFACT_DIR = ML_ROOT / "artifacts" / "demand_forecasting"
RESULT_PATH = ARTIFACT_DIR / "engine_benchmark.json"
HORIZON = 14
TEST_WINDOWS = 6
VALIDATION_WINDOWS = 6
GRID = TEST_WINDOWS + VALIDATION_WINDOWS + engine.MAX_WINDOWS
MARGINS = (0.0, 0.1, 0.2, 0.3, 1.0)
PRODUCTS = 150
SEED = 42
LEAD_DAYS = 7
REVIEW_DAYS = 7
SERVICE_LEVEL = 0.95
TRADE_OFF_LEVELS = (0.8, 0.9, 0.95, 0.99, 0.999)

BANK_HOLIDAYS = {
    date(2009, 12, 25), date(2009, 12, 28),
    date(2010, 1, 1), date(2010, 4, 2), date(2010, 4, 5), date(2010, 5, 3), date(2010, 5, 31),
    date(2010, 8, 30), date(2010, 12, 27), date(2010, 12, 28),
    date(2011, 1, 3), date(2011, 4, 22), date(2011, 4, 25), date(2011, 4, 29), date(2011, 5, 2),
    date(2011, 5, 30), date(2011, 8, 29), date(2011, 12, 26), date(2011, 12, 27),
}


def uk_events(days) -> dict[str, np.ndarray]:
    days = list(days)
    return {
        "bank_holiday": np.array([day in BANK_HOLIDAYS for day in days], dtype=bool),
        "christmas_shopping": np.array([day.month == 11 or (day.month == 12 and day.day <= 24) for day in days], dtype=bool),
    }


WEATHER_FILE = "weather_london_2009-12-01_2011-12-09.csv"
WEATHER_COLUMNS = ["temp_max_c", "precipitation_mm"]


def default_weather_path() -> Path:
    return default_data_path().parents[1] / "weather" / WEATHER_FILE


def load_weather(path: Path) -> pd.DataFrame:
    """Daily London weather (Open-Meteo, ERA5): max temperature and rainfall."""

    return pd.read_csv(path, index_col=0, parse_dates=True)[WEATHER_COLUMNS]


def expected_weather(weather: pd.DataFrame, origin: pd.Timestamp, days: pd.DatetimeIndex) -> np.ndarray:
    """What can be known at ``origin``: past averages within a week of each date."""

    past = weather[weather.index < origin]
    day_of_year = past.index.dayofyear.to_numpy()
    rows = []
    for day in days:
        distance = np.abs(day_of_year - day.dayofyear)
        near = np.minimum(distance, 365 - distance) <= 7
        rows.append((past[near] if near.any() else past.tail(28)).mean().to_numpy())
    return np.array(rows)


def weather_adjustment(
    start: date, values: np.ndarray, origin: int, weather: pd.DataFrame, observed: bool = False
) -> np.ndarray:
    """Units to add to a forecast made at ``origin`` because of the weather.

    The effect of temperature and rain is fitted on the product's sales of the
    year before ``origin``, after removing each weekday's average. ``observed``
    uses the weather that really followed, which nobody has when ordering: it
    only shows the most weather could be worth.
    """

    first = max(0, origin - 365)
    days = pd.date_range(pd.Timestamp(start) + pd.Timedelta(days=first), periods=origin - first + HORIZON, freq="D")
    past_days, next_days = days[:-HORIZON], days[-HORIZON:]
    features = weather.reindex(past_days).to_numpy(dtype=float)
    sales = values[first:origin].astype(float)
    weekdays = past_days.dayofweek.to_numpy()
    for day in range(7):
        mask = weekdays == day
        if mask.any():
            sales[mask] -= sales[mask].mean()
    centred = features - features.mean(axis=0)
    scale = np.where(centred.std(axis=0) > 0, centred.std(axis=0), 1.0)
    centred = centred / scale
    # A small ridge penalty: a year of noisy daily sales is weak evidence.
    effect = np.linalg.solve(centred.T @ centred + 10.0 * np.eye(2), centred.T @ sales)
    if observed:
        ahead = weather.reindex(next_days).to_numpy(dtype=float)
    else:
        ahead = expected_weather(weather, next_days[0], next_days)
    return ((ahead - features[-28:].mean(axis=0)) / scale) @ effect


def weather_ablation(series: dict[str, tuple[date, np.ndarray]], weather: pd.DataFrame) -> dict[str, object]:
    """The served combined forecast with and without a weather correction."""

    names = (engine.FALLBACK, "last_week", "moving_average")
    stored = {}
    for code, (start, values) in series.items():
        predictions = product_predictions(start, values, names)
        for label, observed in (("with_expected_weather", False), ("with_observed_weather", True)):
            predictions[label] = {
                origin: np.maximum(made + weather_adjustment(start, values, origin, weather, observed), 0)
                for origin, made in predictions[engine.FALLBACK].items()
            }
        stored[code] = predictions
    labels = (engine.FALLBACK, "with_expected_weather", "with_observed_weather")
    parts = {
        "validation": range(TEST_WINDOWS + 1, TEST_WINDOWS + VALIDATION_WINDOWS + 1),
        "test": range(1, TEST_WINDOWS + 1),
    }
    result: dict[str, object] = {"weather": "London daily max temperature and rainfall, Open-Meteo (ERA5), CC BY 4.0"}
    for part, numbers in parts.items():
        rows = evaluate(series, stored, {label: label for label in labels}, numbers)
        result[part] = {
            "metrics": {label: {k: v for k, v in rows[label].items() if not k.startswith("_")} for label in labels},
            "total_wape_minus_combined": {
                label: total_wape_difference(rows[label]["_by_product"], rows[engine.FALLBACK]["_by_product"])
                for label in labels[1:]
            },
        }
    # Used only if the knowable version is clearly better on validation.
    result["keep_weather"] = result["validation"]["total_wape_minus_combined"]["with_expected_weather"]["ci95"][1] < 0
    return result


def add_weather(series: dict[str, tuple[date, np.ndarray]], path: Path) -> None:
    """Add the weather ablation to the saved report without re-fitting every method."""

    report = json.loads(RESULT_PATH.read_text(encoding="utf-8"))
    report["weather_ablation"] = weather_ablation(series, load_weather(path))
    RESULT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report["weather_ablation"], indent=1), flush=True)


def default_data_path() -> Path:
    root = os.environ.get("VEXTRO_ML_DATA")
    base = Path(root) if root else ML_ROOT / "datasets"
    return base / "online_retail_ii" / "online_retail_ii.csv.gz"


def load_series(path: Path, products: int = PRODUCTS) -> tuple[dict[str, tuple[date, np.ndarray]], int]:
    frame = pd.read_csv(
        path,
        usecols=["Invoice", "StockCode", "Quantity", "InvoiceDate", "Price"],
        dtype={"StockCode": str, "Invoice": str},
    )
    frame = frame[(frame["Quantity"] > 0) & (frame["Price"] > 0) & ~frame["Invoice"].str.startswith("C")]
    frame = frame[frame["StockCode"].str.fullmatch(r"\d{5}[A-Za-z]?")]
    frame = frame.assign(day=pd.to_datetime(frame["InvoiceDate"]).dt.normalize())
    daily = frame.groupby(["StockCode", "day"])["Quantity"].sum()
    end = frame["day"].max()
    test_start = end - pd.Timedelta(days=HORIZON * TEST_WINDOWS - 1)
    eligible = []
    for code, sales in daily.groupby(level=0):
        sales = sales.droplevel(0)
        before = sales[(sales.index < test_start) & (sales.index >= test_start - pd.Timedelta(days=365))]
        # Judged on data before the test period only.
        if sales.index.min() <= test_start - pd.Timedelta(days=365) and len(before) >= 30:
            eligible.append(code)
    chosen = sorted(np.random.default_rng(SEED).choice(eligible, min(products, len(eligible)), replace=False))
    series = {}
    for code in chosen:
        sales = daily.loc[code]
        full = sales.reindex(pd.date_range(sales.index.min(), end, freq="D"), fill_value=0)
        series[str(code)] = (full.index[0].date(), full.to_numpy(dtype=float))
    return series, len(eligible)


def grid_origins(length: int) -> list[int]:
    return [length - HORIZON * step for step in range(GRID, 0, -1)]


def product_predictions(
    start: date, values: np.ndarray, names: tuple[str, ...] = tuple(engine.CANDIDATES)
) -> dict[str, dict[int, np.ndarray]]:
    """The forecasts of ``names`` at every grid window they can make."""

    predictions: dict[str, dict[int, np.ndarray]] = {name: {} for name in (*names, "weekday_index")}
    for origin in grid_origins(len(values)):
        if origin < engine.MIN_TRAIN:
            continue
        history = values[:origin]
        for name in names:
            forecast = engine.predict(name, history, start, HORIZON, uk_events)
            if forecast is not None:
                predictions[name][origin] = forecast
        plain = engine.seasonal_index(history, start, HORIZON, None)
        if plain is not None and len(history) >= 56:
            predictions["weekday_index"][origin] = np.maximum(plain, 0)
    return predictions


def engine_choice(
    values: np.ndarray, predictions: dict[str, dict[int, np.ndarray]], origin: int, margin: float, leave_out: tuple[str, ...] = ()
) -> str:
    """What ``engine.forecast_demand`` would pick with the history up to ``origin``."""

    past = [position for position in engine.windows(origin, HORIZON)]
    validation, _test = engine.split_windows(past)
    totals = {
        name: float(np.mean([abs(values[o : o + HORIZON].sum() - made[o].sum()) for o in validation]))
        for name, made in predictions.items()
        if name in engine.CANDIDATES and name not in leave_out and validation and all(o in made for o in past)
    }
    return engine.choose(totals, margin) if totals else "moving_average"


def evaluate(
    series: dict[str, tuple[date, np.ndarray]],
    stored: dict[str, dict[str, dict[int, np.ndarray]]],
    policies: dict[str, object],
    window_numbers: range,
) -> dict[str, dict[str, object]]:
    """Errors of every policy over the given windows (1 = the newest)."""

    results: dict[str, dict[str, object]] = {}
    for label, policy in policies.items():
        actual_all, forecast_all, totals_actual, totals_forecast = [], [], [], []
        relative: dict[str, float] = {}
        by_product: dict[str, tuple[float, float]] = {}
        for code, (start, values) in series.items():
            predictions = stored[code]
            product_error, baseline_error, product_units = 0.0, 0.0, 0.0
            for number in window_numbers:
                origin = len(values) - HORIZON * number
                name = policy(values, predictions, origin) if callable(policy) else policy
                forecast = predictions[name].get(origin)
                if forecast is None:
                    forecast = predictions["moving_average"][origin]
                actual = values[origin : origin + HORIZON]
                actual_all.append(actual)
                forecast_all.append(forecast)
                totals_actual.append(actual.sum())
                totals_forecast.append(forecast.sum())
                product_error += abs(actual.sum() - forecast.sum())
                product_units += actual.sum()
                baseline_error += abs(actual.sum() - predictions["last_week"][origin].sum())
            by_product[code] = (product_error, product_units)
            if baseline_error > 0:
                relative[code] = product_error / baseline_error
        metrics = engine.error_metrics(np.concatenate(actual_all), np.concatenate(forecast_all))
        sold = float(np.sum(totals_actual))
        metrics["window_total_wape"] = round(float(100 * np.sum(np.abs(np.subtract(totals_actual, totals_forecast))) / sold), 2)
        metrics["median_total_error_vs_last_week"] = round(float(np.median(list(relative.values()))), 4)
        results[label] = {**metrics, "_relative": relative, "_by_product": by_product}
    return results


def total_wape_difference(
    first: dict[str, tuple[float, float]], second: dict[str, tuple[float, float]], rounds: int = 2000
) -> dict[str, object]:
    """Window-total WAPE of the first minus the second, resampling products."""

    codes = sorted(first)
    errors_first = np.array([first[code][0] for code in codes])
    errors_second = np.array([second[code][0] for code in codes])
    units = np.array([first[code][1] for code in codes])
    generator = np.random.default_rng(SEED)
    samples = []
    for _ in range(rounds):
        picked = generator.integers(0, len(codes), len(codes))
        samples.append(100 * (errors_first[picked].sum() - errors_second[picked].sum()) / units[picked].sum())
    return {
        "difference": round(float(100 * (errors_first.sum() - errors_second.sum()) / units.sum()), 2),
        "ci95": [round(float(np.quantile(samples, 0.025)), 2), round(float(np.quantile(samples, 0.975)), 2)],
    }


def paired_difference(first: dict[str, float], second: dict[str, float], rounds: int = 2000) -> dict[str, object]:
    """Mean per-product difference of the relative errors (negative = first better)."""

    shared = sorted(set(first) & set(second))
    delta = np.array([first[code] - second[code] for code in shared])
    generator = np.random.default_rng(SEED)
    means = [delta[generator.integers(0, len(delta), len(delta))].mean() for _ in range(rounds)]
    return {
        "products": len(shared),
        "mean_difference": round(float(delta.mean()), 4),
        "ci95": [round(float(np.quantile(means, 0.025)), 4), round(float(np.quantile(means, 0.975)), 4)],
        "share_better": round(float(np.mean(delta < 0)), 3),
    }


def simulate(values: np.ndarray, targets: dict[int, float], first_day: int, end_day: int) -> tuple[float, float, float, int]:
    """Periodic review: order up to the target, delivery after the lead time, lost sales."""

    on_hand = targets[first_day]
    due: dict[int, float] = {}
    sold = demanded = held = 0.0
    short_days = 0
    for day in range(first_day, end_day):
        on_hand += due.pop(day, 0.0)
        wanted = values[day]
        served = min(on_hand, wanted)
        on_hand -= served
        sold += served
        demanded += wanted
        short_days += int(wanted > served)
        held += on_hand
        if (day - first_day) % REVIEW_DAYS == 0 and day in targets:
            order = max(0.0, np.ceil(targets[day] - on_hand - sum(due.values())))
            if order:
                due[day + LEAD_DAYS] = due.get(day + LEAD_DAYS, 0.0) + order
    days = end_day - first_day
    return sold, demanded, held / days, short_days


def inventory_comparison(
    series: dict[str, tuple[date, np.ndarray]],
    stored: dict[str, dict[str, dict[int, np.ndarray]]],
    margin: float,
    window_numbers: range,
    service_level: float = SERVICE_LEVEL,
) -> dict[str, dict[str, float]]:
    """Run the stock simulation over the given windows (1 = the newest)."""

    protection = LEAD_DAYS + REVIEW_DAYS
    z = z_score(service_level)
    labels = ("previous_rule", *(f"engine_{rule}" for rule in engine.SAFETY_RULES))
    totals = {name: {"sold": 0.0, "demanded": 0.0, "cover": [], "short_days": 0, "days": 0} for name in labels}
    for code, (start, values) in series.items():
        first = len(values) - HORIZON * max(window_numbers)
        end = len(values) - HORIZON * (min(window_numbers) - 1)
        method = engine_choice(values, stored[code], first, margin)
        past = engine.windows(first, HORIZON)
        errors = [values[o : o + HORIZON] - stored[code][method][o] for o in past if o in stored[code][method]]
        sigmas = {rule: engine.error_spread(errors, rule) for rule in engine.SAFETY_RULES}
        targets = {name: {} for name in labels}
        for day in range(first, end, REVIEW_DAYS):
            history = values[:day]
            targets["previous_rule"][day] = history.mean() * protection + z * history.std(ddof=1) * np.sqrt(protection)
            forecast = engine.predict(method, history, start, protection, uk_events)
            if forecast is None:
                forecast = engine.predict("moving_average", history, start, protection, uk_events)
            for rule, sigma in sigmas.items():
                targets[f"engine_{rule}"][day] = forecast.sum() + z * sigma * np.sqrt(protection)
        demand_per_day = values[:first].mean()
        for name, level in targets.items():
            sold, demanded, held, short_days = simulate(values, level, first, end)
            bucket = totals[name]
            bucket["sold"] += sold
            bucket["demanded"] += demanded
            bucket["short_days"] += short_days
            bucket["days"] += end - first
            if demand_per_day > 0:
                bucket["cover"].append(held / demand_per_day)
    return {
        name: {
            "fill_rate": round(float(bucket["sold"] / bucket["demanded"]), 4),
            "share_of_days_short": round(bucket["short_days"] / bucket["days"], 4),
            "median_days_of_stock_held": round(float(np.median(bucket["cover"])), 2),
        }
        for name, bucket in totals.items()
    }


def stock_trade_off(
    series: dict[str, tuple[date, np.ndarray]],
    stored: dict[str, dict[str, dict[int, np.ndarray]]],
    margin: float,
    rule: str,
) -> dict[str, list[dict[str, object]]]:
    """Fill rate against stock held when both rules aim at several service levels."""

    parts = {
        "validation": range(TEST_WINDOWS + 1, TEST_WINDOWS + VALIDATION_WINDOWS + 1),
        "test": range(1, TEST_WINDOWS + 1),
    }
    result: dict[str, list[dict[str, object]]] = {}
    for part, numbers in parts.items():
        rows = []
        for level in TRADE_OFF_LEVELS:
            simulated = inventory_comparison(series, stored, margin, numbers, service_level=level)
            rows.append(
                {"service_level": level, "previous_rule": simulated["previous_rule"], "engine": simulated[f"engine_{rule}"]}
            )
        result[part] = rows
    return result


def add_trade_off(series: dict[str, tuple[date, np.ndarray]]) -> None:
    """Add the trade-off to the saved report without re-fitting every method."""

    report = json.loads(RESULT_PATH.read_text(encoding="utf-8"))
    margin, rule = report["chosen_margin"], report["chosen_safety_rule"]
    names = tuple(engine.CANDIDATES) if margin < 1 else (engine.FALLBACK, "moving_average")
    stored = {code: product_predictions(start, values, names) for code, (start, values) in series.items()}
    report["stock_trade_off"] = stock_trade_off(series, stored, margin, rule)
    RESULT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for part, rows in report["stock_trade_off"].items():
        for row in rows:
            old, new = row["previous_rule"], row["engine"]
            print(
                f"{part:10s} level {row['service_level']:<5} previous: fill {old['fill_rate']:.3f} days {old['median_days_of_stock_held']:<6}"
                f" | engine: fill {new['fill_rate']:.3f} days {new['median_days_of_stock_held']}",
                flush=True,
            )


def choose_safety_rule(results: dict[str, dict[str, float]]) -> str:
    """The rule whose fill rate is closest to the target; ties go to less stock."""

    def distance(rule: str) -> tuple[float, float]:
        row = results[f"engine_{rule}"]
        return abs(row["fill_rate"] - SERVICE_LEVEL), row["median_days_of_stock_held"]

    return min(engine.SAFETY_RULES, key=distance)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m demand_forecasting.benchmark")
    parser.add_argument("--data", type=Path, default=default_data_path())
    parser.add_argument("--products", type=int, default=PRODUCTS)
    parser.add_argument("--trade-off-only", action="store_true", help="add the stock trade-off to the saved report")
    parser.add_argument("--weather", type=Path, default=default_weather_path())
    parser.add_argument("--weather-only", action="store_true", help="add the weather ablation to the saved report")
    args = parser.parse_args(argv)
    started = time.perf_counter()
    series, eligible = load_series(args.data, args.products)
    if args.trade_off_only:
        add_trade_off(series)
        return 0
    if args.weather_only:
        add_weather(series, args.weather)
        return 0
    print(f"{eligible} eligible products, benchmarking {len(series)}", flush=True)
    stored = {}
    for index, (code, (start, values)) in enumerate(series.items(), start=1):
        stored[code] = product_predictions(start, values)
        if index % 10 == 0:
            print(f"forecasts for {index}/{len(series)} products after {time.perf_counter() - started:.0f}s", flush=True)

    policies: dict[str, object] = {name: name for name in engine.CANDIDATES}
    policies["weekday_index (calendar model without the calendar)"] = "weekday_index"
    for margin in MARGINS:
        policies[f"engine margin={margin}"] = lambda v, p, o, m=margin: engine_choice(v, p, o, m)
    policies["engine without sarima, margin=0.0"] = lambda v, p, o: engine_choice(v, p, o, 0.0, ("sarima",))

    validation_numbers = range(TEST_WINDOWS + 1, TEST_WINDOWS + VALIDATION_WINDOWS + 1)
    test_numbers = range(1, TEST_WINDOWS + 1)
    validation = evaluate(series, stored, policies, validation_numbers)
    margin = min(MARGINS, key=lambda m: validation[f"engine margin={m}"]["median_total_error_vs_last_week"])
    print("chosen margin on validation:", margin, flush=True)
    stock_validation = inventory_comparison(series, stored, margin, validation_numbers)
    safety_rule = choose_safety_rule(stock_validation)
    print("chosen safety rule on validation:", safety_rule, flush=True)
    test = evaluate(series, stored, policies, test_numbers)
    served = f"engine margin={margin}"
    others = ("last_week", "moving_average", "historical_mean", "combined")

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "engine_version": engine.ENGINE_VERSION,
        "dataset": "UCI Online Retail II daily units per product (UK, 2009-12-01 to 2011-12-09)",
        "products": len(series),
        "eligible_products": eligible,
        "horizon_days": HORIZON,
        "validation_windows": VALIDATION_WINDOWS,
        "test_windows": TEST_WINDOWS,
        "chosen_margin": margin,
        "chosen_safety_rule": safety_rule,
        "validation": {name: {k: v for k, v in row.items() if not k.startswith("_")} for name, row in validation.items()},
        "test": {name: {k: v for k, v in row.items() if not k.startswith("_")} for name, row in test.items()},
        "test_differences": {
            f"{served} minus {other}": paired_difference(test[served]["_relative"], test[other]["_relative"])
            for other in others
        },
        "test_total_wape_differences": {
            f"{served} minus {other}": total_wape_difference(test[served]["_by_product"], test[other]["_by_product"])
            for other in others
        },
        "calendar_ablation": {
            part: {
                **paired_difference(
                    rows["calendar"]["_relative"], rows["weekday_index (calendar model without the calendar)"]["_relative"]
                ),
                "total_wape": total_wape_difference(
                    rows["calendar"]["_by_product"], rows["weekday_index (calendar model without the calendar)"]["_by_product"]
                ),
            }
            for part, rows in (("validation", validation), ("test", test))
        },
        "engine_choices_test": _choice_counts(series, stored, margin),
        "inventory_simulation": {
            "lead_days": LEAD_DAYS,
            "review_days": REVIEW_DAYS,
            "service_level_target": SERVICE_LEVEL,
            "validation": stock_validation,
            "test": inventory_comparison(series, stored, margin, test_numbers),
        },
        "stock_trade_off": stock_trade_off(series, stored, margin, safety_rule),
        "weather_ablation": weather_ablation(series, load_weather(args.weather)) if args.weather.is_file() else None,
        "seconds": round(time.perf_counter() - started, 1),
    }
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    RESULT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    engine.POLICY_PATH.write_text(
        json.dumps(
            {
                "margin": margin,
                "safety_rule": safety_rule,
                "chosen_on": "validation, UCI Online Retail II",
                "generated_at": report["generated_at"],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    for name, row in report["test"].items():
        print(f"  {name:55s} MAE {row['mae']:<8} RMSE {row['rmse']:<9} WAPE {row['wape']:<7} total-WAPE {row['window_total_wape']:<7} vs-last-week {row['median_total_error_vs_last_week']}", flush=True)
    for name, row in report["test_total_wape_differences"].items():
        print("  total-WAPE", name, row, flush=True)
    print("calendar ablation:", report["calendar_ablation"], flush=True)
    print("inventory:", report["inventory_simulation"], flush=True)
    print(f"done in {report['seconds']}s", flush=True)
    return 0


def _choice_counts(series, stored, margin) -> dict[str, int]:
    counts: dict[str, int] = {}
    for code, (_start, values) in series.items():
        for number in range(1, TEST_WINDOWS + 1):
            name = engine_choice(values, stored[code], len(values) - HORIZON * number, margin)
            counts[name] = counts.get(name, 0) + 1
    return dict(sorted(counts.items(), key=lambda item: -item[1]))


if __name__ == "__main__":
    raise SystemExit(main())
