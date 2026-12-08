"""Integration checks for modules 6.4, 6.5, 6.6, and 6.9.

The full FastAPI application is not imported, and PostgreSQL is not contacted.
Sentiment weights are not executed here. The review contract is checked with
a supplied classifier, and a missing checkpoint is checked without loading one.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("DB_PASSWORD", "unit-test-password")
os.environ.setdefault("JWT_SECRET_KEY", "unit-test-jwt-secret-value")
os.environ.setdefault("INGESTION_API_KEY", "unit-test-ingestion-key")

BACKEND = Path(__file__).resolve().parents[2] / "backend"
ML_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
if str(ML_ROOT) not in sys.path:
    sys.path.insert(0, str(ML_ROOT))

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies.auth import get_current_user
from app.api.routes.forecast_integration import router as price_router
from app.api.routes.recommendations import infer_router as recommendation_infer_router
from app.api.routes.recommendations import public_router as recommendation_router
from app.api.routes.review_nlp import router as review_router
from app.api.routes.smart_inventory import infer_router as inventory_infer_router
from app.api.routes.smart_inventory import sme_router as inventory_sme_router
from app.core.database import get_db
from demand_forecasting.service import InventoryServiceError, load_demand_model
from personalization.service import recommend_from_records
from price_forecasting.inference import PriceForecastInferenceError, load_price_model
from sentiment.service import ReviewNlpError, analyze_reviews
from shared.model_cache import drop_cached

INGESTION_KEY = os.environ["INGESTION_API_KEY"]
PRICE_KEYS = {"product_id", "current_price", "forecast_price", "trend", "confidence", "model_version"}
REVIEW_KEYS = {"product_id", "overall_sentiment", "percentages", "aspects", "summary"}
RECOMMENDATION_KEYS = {"user_id", "product_ids", "scores", "reason", "model_version"}
INVENTORY_KEYS = {"business_product_id", "forecast_period", "expected_units", "reorder_point", "confidence"}


def _database():
    yield SimpleNamespace()


def _application() -> FastAPI:
    application = FastAPI()
    application.include_router(price_router)
    application.include_router(review_router)
    application.include_router(recommendation_router)
    application.include_router(recommendation_infer_router)
    application.include_router(inventory_sme_router)
    application.include_router(inventory_infer_router)
    application.dependency_overrides[get_db] = _database
    return application


def _client() -> TestClient:
    return TestClient(_application())


def _headers() -> dict[str, str]:
    return {"X-Ingestion-Key": INGESTION_KEY}


def _prices(count: int = 40) -> list[dict[str, str]]:
    start = date(2024, 1, 1)
    return [
        {
            "observed_date": (start + timedelta(days=offset)).isoformat(),
            "price": "5.40",
        }
        for offset in range(count)
    ]


def _predict(texts: list[str]) -> list[dict[str, float | str]]:
    return [
        {
            "predicted_sentiment": "positive",
            "positive_probability": 0.9,
            "negative_probability": 0.05,
            "neutral_probability": 0.05,
        }
        for _text in texts
    ]


def test_valid_requests_keep_the_four_contracts() -> None:
    price = _client().post(
        "/api/v1/internal/ml/price-forecasts/infer",
        headers=_headers(),
        json={"product_id": 101, "currency": "GBP", "horizon_days": 7, "observations": _prices()},
    )
    assert price.status_code == 200
    price_body = price.json()
    assert PRICE_KEYS <= set(price_body)
    assert price_body["model_version"] == "price-engine-v2"
    assert price_body["current_price"] == "5.40"
    assert price_body["forecast_price"] == "5.40"
    assert price_body["trend"] == "stable"
    # Errors are measured on this series, not borrowed from the Tesco holdout.
    # A price that never changed is the baseline with low confidence.
    assert price_body["confidence"] == pytest.approx(1.0)
    assert price_body["confidence_label"] == "low"
    assert price_body["is_baseline"] is True

    review = analyze_reviews(8, ["The screen is sharp and delivery was fast."], predict_batch=_predict)
    assert REVIEW_KEYS <= set(review)
    assert review["product_id"] == 8
    assert review["overall_sentiment"] == "positive"
    assert sum(review["percentages"].values()) == 100
    assert set(review["aspects"]) == {"quality", "shipping", "durability"}
    assert review["summary"]

    ranking = recommend_from_records(
        25,
        [{"product_id": 10, "product_name": "Ten phone"}, {"product_id": 2, "product_name": "Two phone"}],
    )
    assert RECOMMENDATION_KEYS <= set(ranking)
    assert ranking["user_id"] == 25
    assert ranking["model_version"] == "hybrid_v1"
    assert ranking["product_ids"] == [2, 10]
    assert ranking["scores"] == [0.0, 0.0]

    inventory = _client().post(
        "/api/v1/internal/ml/inventory/infer",
        headers=_headers(),
        json={
            "business_product_id": 19,
            "sales": [
                {"sale_date": "2024-03-01", "quantity": 2},
                {"sale_date": "2024-03-02", "quantity": 4},
            ],
            "current_stock": 1,
            "lead_time_days": 3,
            "planning_days": 0,
        },
    )
    assert inventory.status_code == 200
    inventory_body = inventory.json()
    assert INVENTORY_KEYS <= set(inventory_body)
    assert inventory_body["business_product_id"] == 19
    assert inventory_body["forecast_period"] == "next_30_days"
    # No saved model is used for request sales, so the response must not claim one.
    assert inventory_body["model_version"] == "demand-engine-v2"
    assert inventory_body["selected_model_name"] == "historical_mean"
    assert inventory_body["product_model_loaded"] is False
    assert inventory_body["confidence"] != 0.85


def test_missing_ids_empty_inputs_and_invalid_values_are_rejected() -> None:
    client = _client()
    missing_product = client.post(
        "/api/v1/internal/ml/price-forecasts/infer",
        headers=_headers(),
        json={"currency": "GBP", "observations": _prices()},
    )
    assert missing_product.status_code == 422
    missing_user = client.post(
        "/api/v1/internal/ml/recommendations/infer",
        headers=_headers(),
        json={"products": [{"product_id": 2, "product_name": "Two phone"}]},
    )
    assert missing_user.status_code == 422
    blank_user = client.post(
        "/api/v1/internal/ml/recommendations/infer",
        headers=_headers(),
        json={"user_id": "  ", "products": [{"product_id": 2, "product_name": "Two phone"}]},
    )
    assert blank_user.status_code == 422
    anonymous = client.get("/api/v1/recommendations")
    assert anonymous.status_code == 401
    empty_reviews = client.post(
        "/api/v1/internal/ml/review-insights/infer",
        headers=_headers(),
        json={"product_id": 8, "reviews": []},
    )
    assert empty_reviews.status_code == 422
    short_prices = client.post(
        "/api/v1/internal/ml/price-forecasts/infer",
        headers=_headers(),
        json={"product_id": 101, "currency": "GBP", "observations": _prices(3)},
    )
    assert short_prices.status_code == 422
    negative_price = client.post(
        "/api/v1/internal/ml/price-forecasts/infer",
        headers=_headers(),
        json={
            "product_id": 101,
            "currency": "GBP",
            "observations": [{"observed_date": "2024-01-01", "price": "-1"}] * 40,
        },
    )
    assert negative_price.status_code == 422
    invalid_inventory = client.post(
        "/api/v1/internal/ml/inventory/infer",
        headers=_headers(),
        json={
            "business_product_id": 19,
            "sales": [
                {"sale_date": "2024-03-01", "quantity": 2},
                {"sale_date": "2024-03-02", "quantity": 4},
            ],
            "current_stock": -1,
            "lead_time_days": 3,
        },
    )
    assert invalid_inventory.status_code == 422
    with pytest.raises(ReviewNlpError, match="No reviews"):
        analyze_reviews(8, [], predict_batch=_predict)


def test_missing_user_activity_uses_the_cold_start_response() -> None:
    result = recommend_from_records(
        25,
        [
            {"product_id": 101, "product_name": "Phone"},
            {"product_id": 105, "product_name": "Case"},
        ],
        [],
    )
    assert result["product_ids"] == [101, 105]
    assert result["scores"] == [0.0, 0.0]
    assert result["reason"] == "No product has been rated, so this list follows catalog order."
    assert result["model_version"] == "hybrid_v1"


def test_missing_sales_history_does_not_invent_a_forecast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.services.smart_inventory_service.sme_service.read_business_product",
        lambda *_args, **_kwargs: SimpleNamespace(stock_level=4, reorder_level=1, is_active=True),
    )
    monkeypatch.setattr(
        "app.services.smart_inventory_service.list_sales_for_business_product",
        lambda *_args, **_kwargs: [],
    )
    application = _application()
    application.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=7,
        is_active=True,
        roles=[SimpleNamespace(name="sme")],
    )
    response = TestClient(application).get(
        "/api/v1/sme/organizations/3/products/11/inventory-advice",
        params={"lead_time_days": 5},
    )
    assert response.status_code == 422
    assert "no sales" in response.json()["detail"].lower()
    assert "reorder_point" not in response.json()


def test_a_database_error_is_not_replaced_with_a_prediction(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_args, **_kwargs):
        raise RuntimeError("database connection failed")

    monkeypatch.setattr(
        "app.services.smart_inventory_service.sme_service.read_business_product",
        fail,
    )
    monkeypatch.setattr(
        "app.services.recommendation_service.list_recommendation_catalog",
        fail,
    )
    application = _application()
    application.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=7,
        is_active=True,
        roles=[SimpleNamespace(name="sme"), SimpleNamespace(name="consumer")],
    )
    client = TestClient(application, raise_server_exceptions=False)
    inventory = client.get(
        "/api/v1/sme/organizations/3/products/11/inventory-advice",
        params={"lead_time_days": 5},
    )
    recommendations = client.get("/api/v1/recommendations")
    assert inventory.status_code == 500
    assert recommendations.status_code == 500
    assert "expected_units" not in inventory.text
    assert "product_ids" not in recommendations.text


def test_missing_model_artifacts_are_reported(tmp_path: Path) -> None:
    with pytest.raises(PriceForecastInferenceError, match="not found"):
        load_price_model(tmp_path)
    with pytest.raises(InventoryServiceError, match="not found"):
        load_demand_model(tmp_path)
    from sentiment import models as sentiment_models

    missing = tmp_path / "missing-sentiment"
    missing.mkdir()
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(sentiment_models, "SENTIMENT_DIR", missing)
    try:
        with pytest.raises(ReviewNlpError, match="not found"):
            sentiment_models._sentiment_predictor()
    finally:
        monkeypatch.undo()


def test_saved_models_are_not_read_again_on_the_next_call(monkeypatch: pytest.MonkeyPatch) -> None:
    import price_forecasting.inference as price_inference

    load_price_model()

    def reload_price(*_args, **_kwargs):
        raise AssertionError("The price pickle was loaded again.")

    monkeypatch.setattr(price_inference.ARIMAResults, "load", reload_price)
    assert load_price_model()["model_version"] == "price-arima-v1"

    import demand_forecasting.service as demand_service

    calls = {"count": 0}
    real_loads = json.loads

    def counting_loads(text: str, *args, **kwargs):
        calls["count"] += 1
        return real_loads(text, *args, **kwargs)

    drop_cached()
    monkeypatch.setattr(demand_service.json, "loads", counting_loads)
    load_demand_model()
    first = calls["count"]
    assert first >= 2
    load_demand_model()
    assert calls["count"] == first

    model_path = ML_ROOT / "artifacts" / "personalization" / "collaborative_model.npz"
    if not model_path.is_file():
        return
    from personalization.service import _saved_item_model

    _saved_item_model()

    def reload_collaborative(*_args, **_kwargs):
        raise AssertionError("The collaborative model was loaded again.")

    monkeypatch.setattr("personalization.collaborative.np.load", reload_collaborative)
    _saved_item_model()
