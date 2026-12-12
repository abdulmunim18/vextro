"""Unit tests for price inference and the internal forecast route."""

from __future__ import annotations

import csv
import json
import os
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

os.environ.setdefault("DB_PASSWORD", "unit-test-password")
os.environ.setdefault("JWT_SECRET_KEY", "unit-test-jwt-secret-value")
os.environ.setdefault("INGESTION_API_KEY", "unit-test-ingestion-key")

import sys

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.api.routes.forecast_integration import router
from app.schemas.price_intelligence import (
    PriceForecastDecisionResponse,
    PriceForecastInferenceRequest,
)
from price_forecasting.inference import (
    PriceForecastInferenceError,
    infer_price_forecast,
    load_price_model,
)

TRAIN_PATH = REPO_ROOT / "ml" / "datasets" / "price_train_tesco_nescafe_300g.csv"
SAMPLE_DIR = REPO_ROOT / "ml" / "price_forecasting" / "samples"
INGESTION_KEY = "unit-test-ingestion-key"


def _train_observations() -> list[dict[str, object]]:
    with TRAIN_PATH.open(newline="", encoding="utf-8") as handle:
        return [
            {"observed_date": row["date"][:10], "price": row["price"]}
            for row in csv.DictReader(handle)
        ]


def _constant_history(days: int, price: str = "5.40") -> list[dict[str, str]]:
    start = date(2024, 1, 1)
    return [
        {"observed_date": (start + timedelta(days=offset)).isoformat(), "price": price}
        for offset in range(days)
    ]


def test_saved_model_confidence_comes_from_the_holdout_smape() -> None:
    model = load_price_model()

    assert model["model_version"] == "price-arima-v1"
    assert model["order"] == (0, 1, 0)
    assert model["trend"] == "n"
    assert model["model_source"] == "arima_model.pkl"
    assert model["holdout_points"] == 14
    assert model["confidence"] == Decimal("0.8571")
    assert model["confidence_label"] == "low"
    expected = Decimal("1") - (Decimal(str(model["holdout_smape"])) / Decimal("100"))
    assert model["confidence"] == expected.quantize(Decimal("0.0001"))


def test_tesco_history_is_forecast_by_a_model_tested_on_that_history() -> None:
    observations = _train_observations()
    result = infer_price_forecast(
        101,
        observations,
        currency="gbp",
        horizon_days=14,
    )

    assert result["product_id"] == 101
    assert result["current_price"] == Decimal("5.40")
    assert result["model_version"] == "price-engine-v2"
    assert result["currency"] == "GBP"
    assert result["as_of_date"] == date(2024, 3, 30)
    assert result["forecast"][0]["forecast_date"] == date(2024, 3, 31)
    assert result["forecast"][-1]["forecast_date"] == date(2024, 4, 13)
    assert len(result["forecast"]) == 14
    # Errors come from this history's own test windows, for every model.
    comparison = result["model_comparison"]
    assert {"naive", "arima", "exponential_smoothing", "drift"} <= set(comparison)
    assert comparison[result["model_name"]]["smape"] == result["holdout_smape"]
    assert result["holdout_points"] > 0
    assert result["confidence"] == pytest.approx(1 - result["holdout_smape"] / 100, abs=1e-4)
    # A shelf price that moves in rare steps: when no model beats the last
    # price, the response must say so and show exactly that price.
    if result["is_baseline"]:
        assert [point["predicted_price"] for point in result["forecast"]] == [Decimal("5.40")] * 14
        assert result["trend"] == "stable"
        assert any("repeats the last observed price" in item for item in result["limitations"])
    else:
        assert result["holdout_relative_mae"] is not None
    assert [point["observed_date"] for point in result["anomalies"]] == [
        date(2024, 1, 23),
        date(2024, 2, 20),
        date(2024, 2, 24),
    ]
    assert all(point["treated_as_data_error"] is False for point in result["anomalies"])
    limitation_text = " ".join(result["limitations"])
    assert "not a data error" in limitation_text
    assert "does not check" in limitation_text
    validated = PriceForecastDecisionResponse.model_validate(result)
    assert validated.forecast_price == result["forecast_price"]

    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    request = {
        "product_id": 101,
        "currency": "GBP",
        "horizon_days": 14,
        "observations": observations,
    }
    (SAMPLE_DIR / "inference_request.json").write_text(
        json.dumps(request, indent=2),
        encoding="utf-8",
    )
    (SAMPLE_DIR / "inference_response.json").write_text(
        json.dumps(validated.model_dump(mode="json"), indent=2),
        encoding="utf-8",
    )


def test_a_falling_history_is_forecast_to_keep_falling() -> None:
    observations = [
        {
            "observed_date": date(2024, 1, 1) + timedelta(days=offset),
            "price": 80 - offset,
        }
        for offset in range(40)
    ]
    result = infer_price_forecast(7, observations, currency="GBP", horizon_days=3)

    assert result["current_price"] == Decimal("41.00")
    assert result["is_baseline"] is False
    assert [point["predicted_price"] for point in result["forecast"]] == [
        Decimal("40.00"),
        Decimal("39.00"),
        Decimal("38.00"),
    ]
    assert result["trend"] == "decreasing"
    assert result["holdout_relative_mae"] < 0.1


def test_invalid_histories_are_rejected() -> None:
    with pytest.raises(PriceForecastInferenceError, match="40"):
        infer_price_forecast(1, _constant_history(39), currency="GBP")

    missing = _constant_history(40)
    missing[10]["price"] = None
    with pytest.raises(PriceForecastInferenceError, match="Missing price"):
        infer_price_forecast(1, missing, currency="GBP")

    duplicate = _constant_history(40)
    duplicate[-1]["observed_date"] = duplicate[0]["observed_date"]
    with pytest.raises(PriceForecastInferenceError, match="Duplicate"):
        infer_price_forecast(1, duplicate, currency="GBP")

    negative = _constant_history(40)
    negative[0]["price"] = "0"
    with pytest.raises(PriceForecastInferenceError, match="positive"):
        infer_price_forecast(1, negative, currency="GBP")

    with pytest.raises(PriceForecastInferenceError, match="three letters"):
        infer_price_forecast(1, _constant_history(40), currency="GB")


def test_the_currency_and_confidence_come_from_the_request() -> None:
    result = infer_price_forecast(101, _train_observations(), currency="PKR")

    assert result["currency"] == "PKR"
    assert 0 <= result["confidence"] <= 1
    assert not any("GBP" in item for item in result["limitations"])


def test_schema_requires_forty_observations_and_a_positive_price() -> None:
    with pytest.raises(ValidationError):
        PriceForecastInferenceRequest.model_validate(
            {
                "product_id": 101,
                "currency": "GBP",
                "observations": _constant_history(39),
            }
        )
    with pytest.raises(ValidationError):
        PriceForecastInferenceRequest.model_validate(
            {
                "product_id": 101,
                "currency": "GBP",
                "observations": _constant_history(39) + [
                    {"observed_date": "2024-06-01", "price": 0}
                ],
            }
        )


def test_infer_route_requires_the_ingestion_key_and_returns_the_decision() -> None:
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    body = {
        "product_id": 101,
        "currency": "GBP",
        "horizon_days": 2,
        "observations": _constant_history(40),
    }

    missing_key = client.post("/api/v1/internal/ml/price-forecasts/infer", json=body)
    assert missing_key.status_code == 401

    too_short = client.post(
        "/api/v1/internal/ml/price-forecasts/infer",
        headers={"X-Ingestion-Key": INGESTION_KEY},
        json={**body, "observations": _constant_history(5)},
    )
    assert too_short.status_code == 422

    response = client.post(
        "/api/v1/internal/ml/price-forecasts/infer",
        headers={"X-Ingestion-Key": INGESTION_KEY},
        json=body,
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["product_id"] == 101
    assert payload["current_price"] == "5.40"
    assert payload["forecast_price"] == "5.40"
    assert payload["trend"] == "stable"
    # A price that never changed gives no evidence about changes: low label.
    assert payload["confidence"] == pytest.approx(1.0)
    assert payload["model_version"] == "price-engine-v2"
    assert payload["confidence_label"] == "low"
    assert payload["is_baseline"] is True
    assert payload["model_order"] == [0, 1, 0]
