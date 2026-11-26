"""Build the sample price-intelligence report for the Tesco 300g series.

The anomaly scan describes every observed price, including the held-out
fortnight. The trend and best-value score use 30 March 2024, the origin of
the ARIMA forecast. They do not treat the later £4.50 shelf price as if the
forecast had known it.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from price_forecasting.anomaly import detect_price_anomalies
from price_forecasting.best_value import score_best_value
from price_forecasting.plots import save_price_intelligence_figures
from price_forecasting.trend import classify_price_trend

ML_ROOT = Path(__file__).resolve().parents[1]
CALENDAR_PATH = ML_ROOT / "datasets" / "price_daily_calendar_tesco_nescafe_300g.csv"
TRAIN_PATH = ML_ROOT / "datasets" / "price_train_tesco_nescafe_300g.csv"
TEST_PATH = ML_ROOT / "datasets" / "price_test_tesco_nescafe_300g.csv"
ARIMA_PATH = ML_ROOT / "artifacts" / "price_arima" / "forecast.csv"
LSTM_PATH = ML_ROOT / "artifacts" / "price_lstm" / "forecast.csv"
FIGURE_DIR = ML_ROOT / "figures"
ARTIFACT_DIR = ML_ROOT / "artifacts" / "price_intelligence"


def build_report() -> dict[str, object]:
    """Run anomaly detection, trend classification, and best-value scoring."""

    calendar = pd.read_csv(CALENDAR_PATH)
    train = pd.read_csv(TRAIN_PATH)
    test = pd.read_csv(TEST_PATH)
    arima = pd.read_csv(ARIMA_PATH)
    lstm = pd.read_csv(LSTM_PATH)

    observations = [
        {
            "date": str(row.date)[:10],
            "price": None if row.price_status != "observed" else float(row.price),
        }
        for row in calendar.itertuples(index=False)
    ]
    anomaly_report = detect_price_anomalies(observations)

    current_price = float(train.iloc[-1]["price"])
    current_date = str(train.iloc[-1]["date"])[:10]
    arima_forecast = [
        {"date": str(row.date)[:10], "predicted_price": float(row.arima_prediction)}
        for row in arima.itertuples(index=False)
    ]
    trend_report = classify_price_trend(
        current_price,
        arima_forecast,
        forecast_name="ARIMA(0, 1, 0)",
        currency="GBP",
    )
    trend_report["as_of_date"] = current_date
    trend_report["decision_forecast"] = True

    lstm_forecast = [
        {"date": str(row.date)[:10], "predicted_price": float(row.lstm_prediction)}
        for row in lstm.itertuples(index=False)
    ]
    experimental_trend = classify_price_trend(
        current_price,
        lstm_forecast,
        forecast_name="LSTM experimental",
        currency="GBP",
    )
    experimental_trend["decision_forecast"] = False
    experimental_trend["status"] = "experimental"

    history = [float(price) for price in train["price"]]
    score_report = score_best_value(
        current_price,
        history,
        arima_forecast,
        trend=str(trend_report["trend"]),
        competitor_prices=None,
        currency="GBP",
    )
    score_report["as_of_date"] = current_date
    score_report["history_window"] = f"Training observations through {current_date}"
    score_report["limitations"] = list(score_report["limitations"]) + [
        "The exact title Nescafe Original Instant Coffee 300g occurs only at Tesco in the UK file. No competitor price was added.",
        "The score is the value of the 30 March price against its own training history and the ARIMA forecast. The later £4.50 hold-out price is outside this score.",
        "These are GBP shelf prices from a UK supermarket extract. They are not Daraz or PriceOye results.",
    ]

    return {
        "product_id": str(calendar.iloc[0]["product_id"]),
        "product_name": str(calendar.iloc[0]["product_name"]),
        "platform": str(calendar.iloc[0]["platform"]),
        "currency": "GBP",
        "method_proof": (
            "UK supermarket shelf prices used to demonstrate the components. "
            "This is not a Daraz or PriceOye performance result."
        ),
        "anomaly_detection": anomaly_report,
        "trend": trend_report,
        "experimental_lstm_trend": experimental_trend,
        "best_value": score_report,
        "held_out_actual": [
            {"date": str(row.date)[:10], "price": float(row.price)}
            for row in test.itertuples(index=False)
        ],
    }


def write_report(report: dict[str, object]) -> Path:
    """Save the sample JSON and the three charts."""

    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    output_path = ARTIFACT_DIR / "sample_output.json"
    history = [
        (point["date"], float(point["price"]))
        for point in report["anomaly_detection"]["points"]
        if point["price"] is not None and point["date"] <= report["trend"]["as_of_date"]
    ]
    held_out = [
        (point["date"], float(point["price"]))
        for point in report["held_out_actual"]
    ]
    figure_paths = save_price_intelligence_figures(
        report["anomaly_detection"],
        report["trend"],
        report["best_value"],
        history=history,
        held_out=held_out,
        figure_dir=FIGURE_DIR,
    )
    report = dict(report)
    report["figures"] = figure_paths
    output_path.write_text(
        json.dumps(_json_ready(report), indent=2),
        encoding="utf-8",
    )
    return output_path


def _json_ready(value: object) -> object:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {str(key): _json_ready(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_ready(item) for item in value]
    return value


def main() -> None:
    report = build_report()
    output_path = write_report(report)
    anomalies = report["anomaly_detection"]["anomalies"]
    print("wrote", output_path)
    print("anomaly dates", [point["date"] for point in anomalies])
    print("trend", report["trend"]["trend"], round(float(report["trend"]["percent_change"]), 4))
    print("best value", round(float(report["best_value"]["best_value_score"]), 2))
    print("score basis", report["best_value"]["score_basis"])


if __name__ == "__main__":
    main()
