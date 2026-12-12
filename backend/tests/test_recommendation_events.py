"""Module 6.6: actions recorded over the API change the recommendations."""

from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.brand import Brand
from app.models.canonical_product import CanonicalProduct
from app.models.category import Category
from app.models.consumer_watchlist_item import ConsumerWatchlistItem
from app.models.platform import Platform
from app.models.product_listing import ProductListing
from app.models.product_variant import ProductVariant
from app.models.user import User
from app.models.user_event import UserEvent

PASSWORD = "StrongPass123!"


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:10]}"


def _consumer(client: TestClient, account_type: str = "consumer") -> tuple[dict[str, str], str]:
    email = f"{_unique(account_type)}@example.com"
    assert client.post(
        "/api/v1/auth/register",
        json={"full_name": "Event Shopper", "email": email, "password": PASSWORD, "account_type": account_type},
    ).status_code == 202
    assert client.post("/api/v1/auth/verify-email", json={"email": email, "otp": "123456"}).status_code == 201
    token = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, email


def _products(session: Session, family: str, count: int = 2) -> list[int]:
    """Products whose text only resembles their own family."""

    category = Category(name=_unique(family), slug=_unique(family.lower()), is_active=True)
    brand = Brand(name=_unique(family), slug=_unique(family.lower()), is_active=True)
    platform = Platform(name=_unique("Shop"), code=_unique("shop"), base_url="https://example.com", is_active=True)
    session.add_all([category, brand, platform])
    session.flush()
    identifiers = []
    for number in range(count):
        product = CanonicalProduct(
            category_id=category.id,
            brand_id=brand.id,
            name=f"{family} model {number} {uuid4().hex[:6]}",
            slug=_unique(family.lower()),
            model=_unique("M"),
            description=f"{family} {family}series {family}edition",
            is_active=True,
        )
        session.add(product)
        session.flush()
        variant = ProductVariant(canonical_product_id=product.id, condition="new", is_active=True)
        session.add(variant)
        session.flush()
        session.add(
            ProductListing(
                platform_id=platform.id,
                product_variant_id=variant.id,
                external_id=_unique("listing"),
                title=product.name,
                product_url="https://example.com/p",
                current_price=Decimal("1000"),
                currency="PKR",
                is_available=True,
            )
        )
        identifiers.append(product.id)
    session.commit()
    return identifiers


def _event(client: TestClient, headers: dict[str, str], **payload) -> dict:
    response = client.post("/api/v1/recommendations/events", headers=headers, json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _recommendations(client: TestClient, headers: dict[str, str]) -> dict:
    response = client.get("/api/v1/recommendations?limit=5", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_events_are_validated_and_limited_to_consumers(client: TestClient, database_session: Session) -> None:
    headers, _email = _consumer(client)
    sme_headers, _sme = _consumer(client, "sme")
    view = {"event_type": "product_view", "product_id": 1}

    assert client.post("/api/v1/recommendations/events", json=view).status_code == 401
    assert client.post("/api/v1/recommendations/events", headers=sme_headers, json=view).status_code == 403
    for bad in (
        {"event_type": "product_view"},
        {"event_type": "search", "search_query": "   "},
        {"event_type": "search", "search_query": "phone", "product_id": 1},
        {"event_type": "purchase", "product_id": 1},
    ):
        assert client.post("/api/v1/recommendations/events", headers=headers, json=bad).status_code == 422
    missing = {"event_type": "product_view", "product_id": 99_999_999}
    assert client.post("/api/v1/recommendations/events", headers=headers, json=missing).status_code == 404


def test_recommendations_follow_the_recorded_actions(client: TestClient, database_session: Session) -> None:
    zorba = _products(database_session, "Zorbaphone")
    quibb = _products(database_session, "Quibblaptop")
    headers, email = _consumer(client)
    other_headers, _other = _consumer(client)

    assert _recommendations(client, headers).get("strategy") != "behaviour"

    assert _event(client, headers, event_type="product_view", product_id=zorba[0]) == {"recorded": True}
    assert _event(client, headers, event_type="product_view", product_id=zorba[0]) == {"recorded": False}
    _event(client, headers, event_type="outbound_click", product_id=zorba[0])
    _event(client, other_headers, event_type="product_view", product_id=quibb[0])

    mine = _recommendations(client, headers)
    assert mine["strategy"] == "behaviour"
    assert mine["model_version"] == "behaviour_v1"
    assert mine["product_ids"][0] == zorba[1]
    assert zorba[0] not in mine["product_ids"]
    assert "Zorbaphone" in mine["reason"]
    theirs = _recommendations(client, other_headers)
    assert theirs["product_ids"][0] == quibb[1]

    user = database_session.scalar(select(User).where(User.email == email))
    stored = database_session.scalar(select(func.count(UserEvent.id)).where(UserEvent.user_id == user.id))
    assert stored == 2

    erased = client.delete("/api/v1/recommendations/events", headers=headers)
    assert erased.json() == {"deleted": 2}
    assert _recommendations(client, headers).get("strategy") != "behaviour"
    assert _recommendations(client, other_headers)["strategy"] == "behaviour"


def test_searches_and_saved_products_also_count(client: TestClient, database_session: Session) -> None:
    vexel = _products(database_session, "Vexeltablet")
    morph = _products(database_session, "Morphwatch")
    searcher, _email = _consumer(client)
    saver, saver_email = _consumer(client)

    _event(client, searcher, event_type="search", search_query="Vexeltablet")
    found = _recommendations(client, searcher)
    assert found["strategy"] == "behaviour"
    assert found["product_ids"][0] in vexel

    user = database_session.scalar(select(User).where(User.email == saver_email))
    database_session.add(ConsumerWatchlistItem(user_id=user.id, canonical_product_id=morph[0]))
    database_session.commit()
    saved = _recommendations(client, saver)
    assert saved["strategy"] == "behaviour"
    assert saved["product_ids"][0] == morph[1]
