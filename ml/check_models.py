"""Load the saved models of modules 6.4, 6.5, 6.6 and 6.9. Nothing is trained.

    python ml/check_models.py              from the repository root
    python ml/check_models.py --strict     fail if a large model is not available

Each module runs one small prediction. Without PyTorch or ``git lfs pull`` the
large models are reported as unavailable and the lighter ones are used.
"""

from __future__ import annotations

import argparse
import json
import sys
import warnings
from pathlib import Path

ML_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ML_ROOT))

ARTIFACTS = ML_ROOT / "artifacts"


def device_line() -> str:
    try:
        from shared.device import select_device

        return select_device().type
    except ImportError:
        return "cpu (PyTorch is not installed)"


def sample(module: str, name: str) -> dict:
    return json.loads((ML_ROOT / module / "samples" / name).read_text(encoding="utf-8"))


def check_price() -> tuple[bool, str]:
    from price_forecasting.inference import infer_price_forecast
    from price_forecasting.lstm import GlobalLstm, is_available

    from price_forecasting.inference import load_price_model

    load_price_model()  # the saved ARIMA pickle
    request = sample("price_forecasting", "inference_request.json")
    product_id, observations = request.pop("product_id"), request.pop("observations")
    result = infer_price_forecast(product_id, observations, **request)
    served = f"app forecast {result['forecast_price']} ({result['model_version']})"
    if not is_available():
        return False, f"{served}; the LSTM needs PyTorch, so statistical models are used"
    model = GlobalLstm.load(ARTIFACTS / "price_forecasting" / "lstm")
    forecast = model.predict([float(row["price"]) for row in observations], 7)
    return True, f"{served}; saved LSTM loaded, 7-day forecast starts at {forecast[0]:.2f}"


def check_sentiment() -> tuple[bool, str]:
    from sentiment.classifier import load_classifier

    predict, meta = load_classifier()
    labels = [row["predicted_sentiment"] for row in predict(["Great phone", "bilkul bekar, paisay zaya"])]
    complete = meta["name"] == "ensemble"
    note = "" if complete else f"; skipped {meta['skipped']}"
    return complete, f"{meta['label']} answered {labels}{note}"


def check_personalization() -> tuple[bool, str]:
    from personalization.service import recommend_from_records

    if not (ARTIFACTS / "personalization" / "behaviour_config.json").is_file():
        return False, "behaviour_config.json is missing"
    request = sample("personalization", "recommendation_request.json")
    user_id, products = request.pop("user_id"), request.pop("products")
    interactions = request.pop("interactions", None)
    result = recommend_from_records(user_id, products, interactions, **request)
    return True, f"ranked {len(result['product_ids'])} sample products ({result['model_version']})"


def check_inventory() -> tuple[bool, str]:
    from demand_forecasting.service import advise_inventory

    if not (ARTIFACTS / "demand_forecasting" / "engine_policy.json").is_file():
        return False, "engine_policy.json is missing"
    request = sample("demand_forecasting", "inventory_request.json")
    result = advise_inventory(request.pop("business_product_id"), **request)
    from statsmodels.tsa.statespace.sarimax import SARIMAXResults

    saved = sorted((ARTIFACTS / "demand_forecasting" / "forecast" / "models").glob("*.pkl"))
    for path in saved:
        SARIMAXResults.load(path).forecast(1)
    return bool(saved), f"advice calculated ({result['model_version']}); {len(saved)} saved SARIMA models loaded"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check that the saved models load.")
    parser.add_argument("--strict", action="store_true", help="exit 1 if a large model is unavailable")
    args = parser.parse_args(argv)
    warnings.filterwarnings("ignore")
    print(f"device: {device_line()}")
    failed = incomplete = False
    checks = (
        ("6.4 price forecasting", check_price),
        ("6.5 review sentiment", check_sentiment),
        ("6.6 personalization", check_personalization),
        ("6.9 inventory and demand", check_inventory),
    )
    for name, check in checks:
        try:
            complete, message = check()
        except Exception as error:
            failed = True
            print(f"FAIL     {name}: {type(error).__name__}: {error}")
            continue
        incomplete = incomplete or not complete
        print(f"{'OK     ' if complete else 'LIMITED'}  {name}: {message}")
    return 1 if failed or (args.strict and incomplete) else 0


if __name__ == "__main__":
    raise SystemExit(main())
