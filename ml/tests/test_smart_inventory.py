"""Smart inventory service, contract, and SME route.

The full FastAPI application is not imported. Importing it constructs the
database engine from backend settings and starts the schedulers. These tests
build a small app around the inventory routes and override the database
dependency so PostgreSQL is not contacted.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("DB_PASSWORD", "not-used-by-inventory-tests")
os.environ.setdefault("JWT_SECRET_KEY", "not-used-by-inventory-tests")
os.environ.setdefault("INGESTION_API_KEY", "inventory-test-key")

BACKEND = Path(__file__).resolve().parents[2] / "backend"
ML_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
if str(ML_ROOT) not in sys.path:
    sys.path.insert(0, str(ML_ROOT))

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.dependencies.auth import get_current_user
from app.api.routes.smart_inventory import infer_router, sme_router
from app.core.database import get_db
from app.repositories.smart_inventory_repository import sales_for_business_product_statement
from demand_forecasting.contracts import InventoryInferRequest, SmartInventoryResponse
from demand_forecasting.service import InventoryServiceError, advise_inventory, skill_confidence

SAMPLES = ML_ROOT / "demand_forecasting" / "samples"
EVALUATION = ML_ROOT / "artifacts" / "demand_forecasting" / "forecast" / "evaluation.json"
PANEL = ML_ROOT / "artifacts" / "demand_forecasting" / "prepared" / "daily_demand.csv"
MODEL = ML_ROOT / "artifacts" / "demand_forecasting" / "forecast" / "models" / "P00001.pkl"
INGESTION_KEY = os.environ["INGESTION_API_KEY"]
REQUIRED = {
    "business_product_id",
    "forecast_period",
    "expected_units",
    "reorder_point",
    "confidence",
}


def _database():
    session = SimpleNamespace(commit=_forbid_commit, flush=_forbid_commit)
    yield session


def _forbid_commit() -> None:
    raise AssertionError("Inventory advice must not write to the database.")


def _application() -> FastAPI:
    application = FastAPI()
    application.include_router(sme_router)
    application.include_router(infer_router)
    application.dependency_overrides[get_db] = _database
    return application


def _user(role: str, user_id: int = 7) -> SimpleNamespace:
    return SimpleNamespace(id=user_id, is_active=True, roles=[SimpleNamespace(name=role)])


def _require_artifacts() -> None:
    if not EVALUATION.is_file():
        pytest.skip("The demand evaluation artifact is not available.")


def _sales(level: int) -> list[dict[str, object]]:
    return [
        {"sale_date": "2024-05-01", "quantity": level},
        {"sale_date": "2024-05-02", "quantity": level},
        {"sale_date": "2024-05-03", "quantity": level},
        {"sale_date": "2024-05-04", "quantity": level},
    ]


def test_confidence_is_skill_against_the_naive_forecast() -> None:
    assert skill_confidence(1, 4) == 0.75
    assert skill_confidence(5, 4) == 0
    assert skill_confidence(0, 0) == 1
    assert skill_confidence(1, 0) == 0
    with pytest.raises(InventoryServiceError):
        skill_confidence(-1, 4)


def test_same_day_sales_are_summed_and_a_gap_can_be_zero() -> None:
    _require_artifacts()
    summed = advise_inventory(
        4,
        sales=[
            {"sale_date": "2024-01-01", "quantity": 5},
            {"sale_date": "2024-01-01", "quantity": 3},
            {"sale_date": "2024-01-02", "quantity": 1},
        ],
        current_stock=0,
        lead_time_days=1,
        planning_days=0,
    )
    assert summed["preprocessing"]["quantity_sum"] == 9
    assert summed["preprocessing"]["history_days"] == 2
    assert summed["average_daily_demand"] == 4.5
    gapped = advise_inventory(
        4,
        sales=[
            {"sale_date": "2024-01-01", "quantity": 2},
            {"sale_date": "2024-01-03", "quantity": 4},
        ],
        current_stock=0,
        lead_time_days=1,
        planning_days=0,
        gap_policy="zero_inside_own_window",
    )
    observed = advise_inventory(
        4,
        sales=[
            {"sale_date": "2024-01-01", "quantity": 2},
            {"sale_date": "2024-01-03", "quantity": 4},
        ],
        current_stock=0,
        lead_time_days=1,
        planning_days=0,
        gap_policy="observed_days_only",
    )
    assert gapped["preprocessing"]["history_days"] == 3
    assert gapped["preprocessing"]["zero_days"] == 1
    assert gapped["average_daily_demand"] == 2
    assert observed["average_daily_demand"] == 3
    assert observed["preprocessing"]["history_days"] == 2


def test_high_demand_and_a_sudden_increase_raise_expected_units() -> None:
    _require_artifacts()
    shared = {"current_stock": 0, "lead_time_days": 7, "planning_days": 0}
    high = advise_inventory(4, sales=_sales(20), **shared)
    low = advise_inventory(4, sales=_sales(1), **shared)
    sudden = advise_inventory(
        4,
        sales=[
            {"sale_date": "2024-06-01", "quantity": 1},
            {"sale_date": "2024-06-02", "quantity": 1},
            {"sale_date": "2024-06-03", "quantity": 1},
            {"sale_date": "2024-06-04", "quantity": 1},
            {"sale_date": "2024-06-05", "quantity": 1},
            {"sale_date": "2024-06-06", "quantity": 10},
            {"sale_date": "2024-06-07", "quantity": 10},
        ],
        **shared,
    )
    flat = advise_inventory(4, sales=_sales(1) + [
        {"sale_date": "2024-05-05", "quantity": 1},
        {"sale_date": "2024-05-06", "quantity": 1},
        {"sale_date": "2024-05-07", "quantity": 1},
    ], **shared)
    assert high["expected_units"] > low["expected_units"]
    assert high["reorder_point"] > low["reorder_point"]
    assert sudden["average_daily_demand"] > flat["average_daily_demand"]
    assert sudden["expected_units"] > flat["expected_units"]


def test_zero_demand_has_no_reorder_point_and_no_order() -> None:
    _require_artifacts()
    result = advise_inventory(
        4,
        daily_demand=[
            {"sale_date": "2024-01-01", "daily_demand": 0},
            {"sale_date": "2024-01-02", "daily_demand": 0},
            {"sale_date": "2024-01-03", "daily_demand": 0},
            {"sale_date": "2024-01-04", "daily_demand": 0},
        ],
        current_stock=4,
        lead_time_days=5,
        planning_days=0,
    )
    assert result["expected_units"] == 0
    assert result["safety_stock"] == 0
    assert result["reorder_point"] == 0
    assert result["recommended_order_quantity"] == 0
    assert result["stock_status"] == "above_reorder_point"
    assert result["low_stock"] is False


def test_a_longer_lead_time_and_low_stock_change_the_recommendation() -> None:
    _require_artifacts()
    varied = [
        {"sale_date": "2024-05-01", "quantity": 2},
        {"sale_date": "2024-05-02", "quantity": 4},
        {"sale_date": "2024-05-03", "quantity": 6},
        {"sale_date": "2024-05-04", "quantity": 8},
    ]
    short = advise_inventory(4, sales=varied, current_stock=8, lead_time_days=1, planning_days=7)
    long = advise_inventory(4, sales=varied, current_stock=8, lead_time_days=30, planning_days=7)
    empty = advise_inventory(4, sales=varied, current_stock=0, lead_time_days=6, planning_days=7)
    assert long["safety_stock"] > short["safety_stock"]
    assert long["reorder_point"] > short["reorder_point"]
    assert empty["stock_status"] == "below_reorder_point"
    assert empty["low_stock"] is True
    assert empty["recommended_order_quantity"] == empty["recommended_stock"]
    assert empty["recommended_stock"] > empty["reorder_point"]


def test_missing_stock_or_lead_time_is_not_invented() -> None:
    _require_artifacts()
    with pytest.raises(InventoryServiceError, match="current_stock"):
        advise_inventory(4, sales=_sales(2), current_stock=None, lead_time_days=5)
    with pytest.raises(InventoryServiceError, match="lead_time_days"):
        advise_inventory(4, sales=_sales(2), current_stock=8, lead_time_days=None)
    with pytest.raises(InventoryServiceError, match="greater than zero"):
        advise_inventory(
            4,
            sales=[{"sale_date": "2024-01-01", "quantity": -2}, {"sale_date": "2024-01-02", "quantity": 1}],
            current_stock=1,
            lead_time_days=1,
        )


def test_a_saved_model_is_not_applied_to_another_products_sales() -> None:
    _require_artifacts()
    with pytest.raises(InventoryServiceError, match="not applied"):
        advise_inventory(
            101,
            sales=_sales(3),
            trained_product_id="P00001",
            current_stock=8,
            lead_time_days=7,
            forecast_method="saved_sarima",
        )
    with pytest.raises(InventoryServiceError, match="unsupported"):
        advise_inventory(101, trained_product_id="../P00001", current_stock=8, lead_time_days=7)


def test_method_proof_response_uses_the_saved_series_and_the_skill_score() -> None:
    if not (EVALUATION.is_file() and PANEL.is_file() and MODEL.is_file() and (SAMPLES / "inventory_response.json").is_file()):
        pytest.skip("The method-proof sample has not been written.")
    request = json.loads((SAMPLES / "inventory_request.json").read_text(encoding="utf-8"))
    expected = json.loads((SAMPLES / "inventory_response.json").read_text(encoding="utf-8"))
    actual = json.loads(json.dumps(advise_inventory(**request)))
    assert actual == expected
    assert REQUIRED <= set(actual)
    assert actual["business_product_id"] == 101
    assert actual["demand_series_id"] == "P00001"
    assert actual["demand_series_label"] == "prepared_synthetic_panel"
    assert actual["stock_source"] == "request"
    assert actual["lead_time_source"] == "request"
    assert actual["model_version"] == "demand-sarima-v1"
    assert actual["forecast_method"] == "historical_mean"
    assert actual["product_model_loaded"] is True
    assert actual["confidence"] != 0.85
    assert actual["expected_units"] != 100
    assert actual["reorder_point"] != 65
    assert actual["confidence"] == skill_confidence(
        actual["confidence_inputs"]["method_mae"],
        actual["confidence_inputs"]["naive_mae"],
    )
    assert actual["reorder_point"] == pytest.approx(
        actual["expected_demand_during_lead_time"] + actual["safety_stock"],
        abs=1e-5,
    )
    assert actual["recommended_order_quantity"] == pytest.approx(
        actual["recommended_stock"] - actual["inventory_position"],
        abs=1e-5,
    )
    assert actual["recommended_order_quantity"] != pytest.approx(actual["reorder_point"])
    assert actual["stored_reorder_level"] is None
    assert actual["seasonality"]["holiday_calendar_joined"] is False
    assert "postgresql" in " ".join(actual["limitations"]).lower() or "PostgreSQL" in " ".join(actual["limitations"])
    SmartInventoryResponse.model_validate(actual)


def test_request_schema_rejects_an_extra_field_and_two_sources() -> None:
    with pytest.raises(ValidationError):
        InventoryInferRequest.model_validate(
            {
                "business_product_id": 101,
                "trained_product_id": "P00001",
                "current_stock": 8,
                "lead_time_days": 7,
                "age": 30,
            }
        )
    with pytest.raises(ValidationError):
        InventoryInferRequest.model_validate(
            {
                "business_product_id": 101,
                "trained_product_id": "P00001",
                "sales": [{"sale_date": "2024-01-01", "quantity": 1}, {"sale_date": "2024-01-02", "quantity": 1}],
                "current_stock": 8,
                "lead_time_days": 7,
            }
        )


def test_sales_query_reads_the_existing_tables_and_does_not_insert() -> None:
    statement = sales_for_business_product_statement(3, 101)
    sql = str(statement)
    assert "sales_records" in sql
    assert "sales_imports" in sql
    assert "business_product_id" in sql
    assert "organization_id" in sql
    assert "INSERT" not in sql.upper()
    assert "reorder_level" not in sql
    assert "lead_time" not in sql


def test_sme_route_requires_an_sme_token_and_uses_stored_stock(monkeypatch: pytest.MonkeyPatch) -> None:
    _require_artifacts()
    monkeypatch.setattr(
        "app.services.smart_inventory_service.sme_service.read_business_product",
        lambda *_args, **_kwargs: SimpleNamespace(stock_level=3, reorder_level=1, is_active=True),
    )
    monkeypatch.setattr(
        "app.services.smart_inventory_service.list_sales_for_business_product",
        lambda *_args, **_kwargs: [(date(2024, 1, 1), 2), (date(2024, 1, 2), 4)],
    )
    application = _application()
    client = TestClient(application)
    anonymous = client.get(
        "/api/v1/sme/organizations/3/products/11/inventory-advice",
        params={"lead_time_days": 5},
    )
    assert anonymous.status_code == 401
    application.dependency_overrides[get_current_user] = lambda: _user("consumer")
    forbidden = client.get(
        "/api/v1/sme/organizations/3/products/11/inventory-advice",
        params={"lead_time_days": 5},
    )
    assert forbidden.status_code == 403
    application.dependency_overrides[get_current_user] = lambda: _user("sme", 15)
    missing_lead = client.get("/api/v1/sme/organizations/3/products/11/inventory-advice")
    assert missing_lead.status_code == 422
    advice = client.get(
        "/api/v1/sme/organizations/3/products/11/inventory-advice",
        params={"lead_time_days": 5, "planning_days": 0},
    )
    assert advice.status_code == 200
    body = advice.json()
    assert body["business_product_id"] == 11
    assert body["current_stock"] == 3
    assert body["stock_source"] == "business_products.stock_level"
    assert body["stored_reorder_level"] == 1
    assert body["reorder_point"] != 1
    assert body["demand_series_label"] == "sales_records"
    # The SME screens use the engine on the product's own sales. Two days are too
    # few to evaluate it, and the response says so instead of reporting a score.
    assert body["forecast_method"] == "auto"
    assert body["model_version"] == "demand-engine-v2"
    assert body["confidence_scope"] == "not_evaluated"
    assert body["confidence"] == 0
    assert body["confidence_inputs"] is None
    assert body["product_model_loaded"] is False
    assert body["saved_model_expected_units"] is None
    assert any("days old" in warning for warning in body["preprocessing"]["warnings"])
    assert REQUIRED <= set(body)


def test_a_missing_product_stays_a_not_found_response(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(*_args, **_kwargs):
        raise HTTPException(status_code=404, detail="The requested business product was not found.")

    monkeypatch.setattr(
        "app.services.smart_inventory_service.sme_service.read_business_product",
        missing,
    )
    application = _application()
    application.dependency_overrides[get_current_user] = lambda: _user("sme")
    response = TestClient(application).get(
        "/api/v1/sme/organizations/3/products/11/inventory-advice",
        params={"lead_time_days": 5},
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "The requested business product was not found."


def test_infer_route_rejects_a_missing_key_and_returns_a_calculated_response() -> None:
    _require_artifacts()
    client = TestClient(_application())
    request = {
        "business_product_id": 19,
        "daily_demand": [
            {"sale_date": "2024-02-01", "daily_demand": 0},
            {"sale_date": "2024-02-02", "daily_demand": 0},
        ],
        "current_stock": 2,
        "lead_time_days": 4,
        "planning_days": 0,
    }
    missing = client.post("/api/v1/internal/ml/inventory/infer", json=request)
    assert missing.status_code == 401
    extra = dict(request)
    extra["age"] = 30
    rejected = client.post(
        "/api/v1/internal/ml/inventory/infer",
        headers={"X-Ingestion-Key": INGESTION_KEY},
        json=extra,
    )
    assert rejected.status_code == 422
    accepted = client.post(
        "/api/v1/internal/ml/inventory/infer",
        headers={"X-Ingestion-Key": INGESTION_KEY},
        json=request,
    )
    assert accepted.status_code == 200
    body = accepted.json()
    assert body["expected_units"] == 0
    assert body["reorder_point"] == 0
    assert body["stock_status"] == "above_reorder_point"
    assert body["business_product_id"] == 19
