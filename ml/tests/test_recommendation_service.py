"""API and ranker tests for the module 6.6 recommendation service.

The full FastAPI application is not imported. Importing it constructs the
database engine from backend settings and starts the schedulers. These tests
build a small app around the recommendation routes and override the database
dependency so PostgreSQL is not contacted.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("DB_PASSWORD", "not-used-by-recommendation-tests")
os.environ.setdefault("JWT_SECRET_KEY", "not-used-by-recommendation-tests")
os.environ.setdefault("INGESTION_API_KEY", "recommendation-test-key")

BACKEND = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.dependencies.auth import get_current_user
from app.api.dependencies.roles import consumer_only
from app.api.routes.recommendations import infer_router, public_router
from app.core.database import get_db
from app.repositories.recommendation_repository import (
    recorded_actions_statement,
    recommendation_catalog_statement,
)
from personalization.contracts import RecommendationInferRequest, RecommendationResponse
from personalization.prepare import PersonalizationDataError
from personalization.service import recommend_from_records

SAMPLES = Path(__file__).resolve().parents[1] / "personalization" / "samples"
REQUEST_PATH = SAMPLES / "recommendation_request.json"
RESPONSE_PATH = SAMPLES / "recommendation_response.json"
INGESTION_KEY = os.environ["INGESTION_API_KEY"]
RESPONSE_KEYS = {"user_id", "product_ids", "scores", "reason", "model_version"}


def _database():
    yield object()


def _application() -> FastAPI:
    application = FastAPI()
    application.include_router(public_router)
    application.include_router(infer_router)
    application.dependency_overrides[get_db] = _database
    return application


def _consumer(application: FastAPI, user_id: int = 25) -> None:
    application.dependency_overrides[consumer_only] = lambda: SimpleNamespace(id=user_id)


def _catalog(monkeypatch: pytest.MonkeyPatch, products: list[dict[str, object]], interactions: list[dict[str, object]]) -> None:
    monkeypatch.setattr(
        "app.services.recommendation_service.list_recommendation_catalog",
        lambda session: products,
    )
    monkeypatch.setattr(
        "app.services.recommendation_service.list_recorded_interactions",
        lambda session: interactions,
    )


def test_unrated_integer_ids_follow_numeric_catalog_order() -> None:
    result = recommend_from_records(
        25,
        [
            {"product_id": 10, "product_name": "Ten phone", "category": "Electronics"},
            {"product_id": 2, "product_name": "Two phone", "category": "Electronics"},
        ],
    )
    assert result == {
        "user_id": 25,
        "product_ids": [2, 10],
        "scores": [0.0, 0.0],
        "reason": "No product has been rated, so this list follows catalog order.",
        "model_version": "hybrid_v1",
    }
    assert set(result) == RESPONSE_KEYS


def test_illustrative_scores_are_not_returned_for_an_unrated_account() -> None:
    result = recommend_from_records(
        25,
        [
            {"product_id": 101, "product_name": "Phone", "category": "Electronics"},
            {"product_id": 105, "product_name": "Case", "category": "Electronics"},
            {"product_id": 109, "product_name": "Cable", "category": "Electronics"},
        ],
    )
    assert result["user_id"] == 25
    assert result["product_ids"] == [101, 105, 109]
    assert result["scores"] == [0.0, 0.0, 0.0]
    assert result["scores"] != [0.94, 0.87, 0.82]
    assert result["reason"] == "No product has been rated, so this list follows catalog order."
    assert "electronics" not in result["reason"].lower()


def test_a_rating_excludes_the_rated_product_and_ineligible_products() -> None:
    request = json.loads(REQUEST_PATH.read_text(encoding="utf-8"))
    result = recommend_from_records(**request)
    assert result["user_id"] == "fixture-user"
    assert result["model_version"] == "hybrid_v1"
    assert set(result) == RESPONSE_KEYS
    assert "rose1" not in result["product_ids"]
    assert "hidden" not in result["product_ids"]
    assert "retired" not in result["product_ids"]
    assert result["product_ids"][0] == "rose2"
    assert result["scores"][0] > 0
    assert "rated" in result["reason"].lower()


def test_saved_sample_matches_the_ranker() -> None:
    request = json.loads(REQUEST_PATH.read_text(encoding="utf-8"))
    expected = json.loads(RESPONSE_PATH.read_text(encoding="utf-8"))
    actual = json.loads(json.dumps(recommend_from_records(**request)))
    assert actual == expected
    assert expected["model_version"] == "hybrid_v1"
    assert expected["scores"] != [0.94, 0.87, 0.82]


def test_a_view_without_a_rating_is_interest_but_not_a_rating() -> None:
    result = recommend_from_records(
        "fixture-user",
        [
            {"product_id": "mint1", "product_name": "Mint soap", "description": "mint herbal soap"},
            {"product_id": "rose1", "product_name": "Rose lotion", "description": "rose floral lotion"},
            {"product_id": "rose2", "product_name": "Rose cream", "description": "rose floral cream"},
        ],
        [{"user_id": "fixture-user", "product_id": "rose1", "interaction_type": "view"}],
    )
    assert result["product_ids"] == ["rose2"]
    assert result["model_version"] == "behaviour_v1"
    assert result["reason"] == "Suggested because you viewed Rose lotion."
    assert "rated" not in result["reason"].lower()


def test_only_a_low_rating_uses_popularity_and_hides_that_product() -> None:
    result = recommend_from_records(
        "low-rater",
        [
            {"product_id": "rose1", "product_name": "Rose lotion", "description": "rose floral lotion"},
            {"product_id": "rose2", "product_name": "Rose cream", "description": "rose floral cream"},
            {"product_id": "mint1", "product_name": "Mint soap", "description": "mint herbal soap"},
        ],
        [
            {"user_id": "low-rater", "product_id": "rose1", "rating": 1},
            {"user_id": "other-rater", "product_id": "rose2", "rating": 5},
            {"user_id": "other-rater", "product_id": "mint1", "rating": 4},
        ],
    )
    assert result["product_ids"] == ["rose2", "mint1"]
    assert result["scores"] == [1.0, 1.0]
    assert "most people rated" in result["reason"]
    assert "similar" not in result["reason"].lower()


def test_selected_category_and_budget_use_the_supplied_context() -> None:
    products = [
        {"product_id": "rose1", "product_name": "Rose lotion", "category": "Skin", "price": 12},
        {"product_id": "rose2", "product_name": "Rose cream", "category": "Skin", "price": 14},
        {"product_id": "mint1", "product_name": "Mint soap", "category": "Bath", "price": 8},
        {"product_id": "luxury1", "product_name": "Luxury oil", "category": "Skin", "price": 80},
        {"product_id": "noprice", "product_name": "Plain balm", "category": "Skin"},
    ]
    category = recommend_from_records("shopper", products, categories=["Skin"])
    assert category["product_ids"] == ["luxury1", "noprice", "rose1", "rose2"]
    assert category["reason"] == "Based on your selected category Skin."
    budget = recommend_from_records("shopper", products, budget_max=20)
    assert budget["product_ids"] == ["mint1", "rose1", "rose2"]
    assert "luxury1" not in budget["product_ids"]
    assert "noprice" not in budget["product_ids"]
    assert budget["reason"] == "Based on your budget of up to 20."


def test_blank_user_duplicate_product_and_bad_rating_are_rejected() -> None:
    product = {"product_id": "rose1", "product_name": "Rose lotion"}
    with pytest.raises(PersonalizationDataError):
        recommend_from_records("  ", [product])
    with pytest.raises(PersonalizationDataError, match="once"):
        recommend_from_records("shopper", [product, dict(product)])
    with pytest.raises(PersonalizationDataError, match="whole number"):
        recommend_from_records(
            "shopper",
            [product],
            [{"user_id": "shopper", "product_id": "rose1", "rating": 4.5}],
        )


def test_saved_beauty_model_is_refused_when_ids_do_not_overlap() -> None:
    with pytest.raises(PersonalizationDataError, match="no product ids in common"):
        recommend_from_records(
            25,
            [{"product_id": 2, "product_name": "Two phone"}],
            collaborative_model="saved_beauty",
        )


def test_response_schema_rejects_a_mismatched_ranking() -> None:
    with pytest.raises(ValidationError):
        RecommendationResponse(
            user_id=25,
            product_ids=[2, 10],
            scores=[0.0],
            reason="No product has been rated, so this list follows catalog order.",
            model_version="hybrid_v1",
        )
    with pytest.raises(ValidationError):
        RecommendationResponse.model_validate(
            {
                "user_id": 25,
                "product_ids": [],
                "scores": [],
                "reason": "No eligible product is in the catalog.",
                "model_version": "hybrid_v2",
            }
        )


def test_infer_request_rejects_a_demographic_field() -> None:
    payload = json.loads(REQUEST_PATH.read_text(encoding="utf-8"))
    payload["age"] = 30
    with pytest.raises(ValidationError):
        RecommendationInferRequest.model_validate(payload)


def test_catalog_query_uses_the_existing_tables() -> None:
    sql = str(recommendation_catalog_statement())
    assert "canonical_products" in sql
    assert "categories" in sql
    assert "brands" in sql
    assert "product_variants" in sql
    assert "product_listings" in sql
    assert "raw_reviews" not in sql
    assert "user_product_interactions" not in sql
    actions = str(recorded_actions_statement(datetime(2026, 1, 1, tzinfo=timezone.utc)))
    assert "user_events" in actions
    assert "consumer_watchlist_items" in actions
    assert "price_alerts" in actions
    assert "raw_reviews" not in actions


def test_infer_route_returns_the_saved_sample() -> None:
    request = json.loads(REQUEST_PATH.read_text(encoding="utf-8"))
    expected = json.loads(RESPONSE_PATH.read_text(encoding="utf-8"))
    response = TestClient(_application()).post(
        "/api/v1/internal/ml/recommendations/infer",
        headers={"X-Ingestion-Key": INGESTION_KEY},
        json=request,
    )
    assert response.status_code == 200
    assert response.json() == expected


def test_infer_route_rejects_a_missing_key_an_extra_field_and_a_foreign_model() -> None:
    request = json.loads(REQUEST_PATH.read_text(encoding="utf-8"))
    client = TestClient(_application())
    missing = client.post("/api/v1/internal/ml/recommendations/infer", json=request)
    assert missing.status_code == 401
    assert missing.json()["detail"] == "Invalid ingestion key."
    extra = dict(request)
    extra["age"] = 30
    rejected = client.post(
        "/api/v1/internal/ml/recommendations/infer",
        headers={"X-Ingestion-Key": INGESTION_KEY},
        json=extra,
    )
    assert rejected.status_code == 422
    foreign = {
        "user_id": 25,
        "products": [{"product_id": 2, "product_name": "Two phone"}],
        "collaborative_model": "saved_beauty",
    }
    overlap = client.post(
        "/api/v1/internal/ml/recommendations/infer",
        headers={"X-Ingestion-Key": INGESTION_KEY},
        json=foreign,
    )
    assert overlap.status_code == 422
    assert "no product ids in common" in overlap.json()["detail"]


def test_authenticated_route_uses_the_token_user_and_recorded_ratings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _catalog(
        monkeypatch,
        [
            {"product_id": "rose1", "product_name": "Rose lotion", "category": "Skin", "price": 12},
            {"product_id": "mint1", "product_name": "Mint soap", "category": "Bath", "price": 8},
        ],
        [
            {"user_id": "a", "product_id": "rose1", "rating": 5},
            {"user_id": "b", "product_id": "rose1", "rating": 4},
            {"user_id": "a", "product_id": "mint1", "rating": 4},
        ],
    )
    application = _application()
    _consumer(application, 25)
    client = TestClient(application)
    response = client.get("/api/v1/recommendations")
    assert response.status_code == 200
    body = response.json()
    assert body["user_id"] == 25
    assert body["product_ids"] == ["rose1", "mint1"]
    assert body["scores"] == [2.0, 1.0]
    assert body["model_version"] == "hybrid_v1"
    assert "most people rated" in body["reason"]
    selected = client.get("/api/v1/recommendations?category=Skin")
    assert selected.status_code == 200
    assert selected.json()["product_ids"] == ["rose1"]
    assert selected.json()["reason"] == "Based on your selected category Skin."
    priced = client.get("/api/v1/recommendations?budget_max=10")
    assert priced.status_code == 200
    assert priced.json()["product_ids"] == ["mint1"]
    assert priced.json()["reason"] == "Based on your budget of up to 10."


def test_authenticated_route_rejects_a_missing_token_another_role_and_a_bad_budget() -> None:
    application = _application()
    client = TestClient(application)
    missing = client.get("/api/v1/recommendations")
    assert missing.status_code == 401
    assert missing.json()["detail"]["code"] == "INVALID_ACCESS_TOKEN"
    application.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=4,
        roles=[SimpleNamespace(name="sme")],
    )
    forbidden = TestClient(application).get("/api/v1/recommendations")
    assert forbidden.status_code == 403
    assert forbidden.json()["detail"]["code"] == "ROLE_NOT_ALLOWED"
    _consumer(application, 25)
    inverted = TestClient(application).get("/api/v1/recommendations?budget_min=30&budget_max=10")
    assert inverted.status_code == 422
    assert "budget_min" in inverted.json()["detail"]
    zero = TestClient(application).get("/api/v1/recommendations?limit=0")
    assert zero.status_code == 422


def test_an_empty_catalog_returns_an_empty_ranking(monkeypatch: pytest.MonkeyPatch) -> None:
    _catalog(monkeypatch, [], [])
    application = _application()
    _consumer(application, 25)
    response = TestClient(application).get("/api/v1/recommendations")
    assert response.status_code == 200
    assert response.json() == {
        "user_id": 25,
        "product_ids": [],
        "scores": [],
        "reason": "No eligible product is in the catalog.",
        "model_version": "hybrid_v1",
    }
