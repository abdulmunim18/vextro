"""Currency layer: conversion, rounding, missing and stale rates, ingestion."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.currency_rate import CurrencyRate
from app.models.product_listing import ProductListing
from app.services.currency_service import MAX_RATE_AGE_DAYS, convert_with_rate, to_pkr
from tests.test_acquisition import (  # noqa: F401 - fixtures used by name
    BASE_CAPTURE_TIME,
    ENDPOINT,
    acquisition_context,
    build_payload,
    configure_ingestion_key,
    ingestion_headers,
)

DAY = BASE_CAPTURE_TIME.date()


@pytest.fixture
def usd_rate(database_session: Session):
    rate = CurrencyRate(currency="USD", rate_to_pkr=Decimal("280.125"), source="test sheet", effective_date=DAY)
    database_session.add(rate)
    database_session.commit()
    yield rate
    database_session.execute(delete(CurrencyRate).where(CurrencyRate.source == "test sheet"))
    database_session.commit()


def test_rounding_is_half_up_to_paisa() -> None:
    assert convert_with_rate(Decimal("1"), Decimal("2.345")) == Decimal("2.35")
    assert convert_with_rate(Decimal("1"), Decimal("2.344")) == Decimal("2.34")
    assert convert_with_rate(Decimal("99.99"), Decimal("280.125")) == Decimal("28009.70")


def test_pkr_needs_no_rate(database_session: Session) -> None:
    result = to_pkr(database_session, Decimal("1500"), "pkr", DAY)
    assert result is not None and result.amount_pkr == Decimal("1500")


def test_missing_future_and_stale_rates_give_no_conversion(database_session: Session, usd_rate) -> None:
    assert to_pkr(database_session, Decimal("10"), "EUR", DAY) is None
    assert to_pkr(database_session, Decimal("10"), "USD", DAY - timedelta(days=1)) is None
    assert to_pkr(database_session, Decimal("10"), "USD", DAY + timedelta(days=MAX_RATE_AGE_DAYS + 1)) is None
    fresh = to_pkr(database_session, Decimal("10"), "usd", DAY + timedelta(days=MAX_RATE_AGE_DAYS))
    assert fresh is not None and fresh.amount_pkr == Decimal("2801.25") and fresh.rate_date == DAY


def test_ingestion_stores_foreign_price_in_pkr_and_keeps_the_original(
    client: TestClient, database_session: Session, acquisition_context, usd_rate
) -> None:
    payload = build_payload(acquisition_context)
    payload.update(currency="USD", current_price=450.0, original_price=500.0)
    response = client.post(ENDPOINT, headers=ingestion_headers(), json=payload)
    assert response.status_code == 201, response.text

    database_session.expire_all()
    listing = database_session.scalar(
        select(ProductListing).where(ProductListing.external_id == acquisition_context["external_id"])
    )
    assert listing.currency == "PKR"
    assert listing.current_price == Decimal("126056.25")
    assert listing.original_price == Decimal("140062.50")
    conversion = listing.raw_payload["currency_conversion"]
    assert conversion["source_currency"] == "USD"
    assert Decimal(conversion["source_amount"]) == Decimal("450")
    assert conversion["rate_date"] == DAY.isoformat()


def test_ingestion_without_a_rate_is_rejected(
    client: TestClient, database_session: Session, acquisition_context
) -> None:
    payload = build_payload(acquisition_context)
    payload["currency"] = "EUR"
    response = client.post(ENDPOINT, headers=ingestion_headers(), json=payload)
    assert response.status_code == 422
    assert "EUR to PKR rate" in response.json()["detail"]
    assert database_session.scalar(
        select(ProductListing).where(ProductListing.external_id == acquisition_context["external_id"])
    ) is None
