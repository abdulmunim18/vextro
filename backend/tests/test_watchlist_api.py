from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.brand import Brand
from app.models.canonical_product import CanonicalProduct
from app.models.category import Category


TEST_PASSWORD = "StrongPassword123!"


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12]}"


def _consumer_headers(client: TestClient) -> dict[str, str]:
    email = f"{_unique('watchlist')}@example.com"
    response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Watchlist Consumer",
            "email": email,
            "password": TEST_PASSWORD,
            "account_type": "consumer",
        },
    )
    assert response.status_code == 202
    assert client.post(
        "/api/v1/auth/verify-email",
        json={"email": email, "otp": "123456"},
    ).status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": TEST_PASSWORD},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _create_product(database_session: Session) -> CanonicalProduct:
    category = Category(
        name=_unique("Watchlist Category"),
        slug=_unique("watchlist-category").lower(),
        is_active=True,
    )
    brand = Brand(
        name=_unique("Watchlist Brand"),
        slug=_unique("watchlist-brand").lower(),
        is_active=True,
    )
    database_session.add_all([category, brand])
    database_session.flush()
    product = CanonicalProduct(
        category_id=category.id,
        brand_id=brand.id,
        name=_unique("Saved Phone"),
        slug=_unique("saved-phone").lower(),
        model="WATCH-1",
        description="Product used for watchlist API tests.",
        specifications={},
        is_active=True,
    )
    database_session.add(product)
    database_session.commit()
    database_session.refresh(product)
    return product


def test_consumer_watchlist_persists_and_is_user_scoped(
    client: TestClient,
    database_session: Session,
) -> None:
    product = _create_product(database_session)
    owner_headers = _consumer_headers(client)
    other_headers = _consumer_headers(client)

    empty = client.get("/api/v1/watchlist", headers=owner_headers)
    assert empty.status_code == 200
    assert empty.json() == {"total": 0, "items": []}

    created = client.post(
        f"/api/v1/watchlist/{product.id}",
        headers=owner_headers,
    )
    assert created.status_code == 201
    assert created.json()["canonical_product_id"] == product.id
    assert created.json()["product"]["name"] == product.name

    duplicate = client.post(
        f"/api/v1/watchlist/{product.id}",
        headers=owner_headers,
    )
    assert duplicate.status_code == 201
    assert duplicate.json()["id"] == created.json()["id"]

    owner_list = client.get("/api/v1/watchlist", headers=owner_headers)
    assert owner_list.status_code == 200
    assert owner_list.json()["total"] == 1
    assert owner_list.json()["items"][0]["product"]["id"] == product.id

    other_list = client.get("/api/v1/watchlist", headers=other_headers)
    assert other_list.status_code == 200
    assert other_list.json() == {"total": 0, "items": []}

    removed = client.delete(
        f"/api/v1/watchlist/{product.id}",
        headers=owner_headers,
    )
    assert removed.status_code == 204
    assert client.get(
        "/api/v1/watchlist", headers=owner_headers
    ).json() == {"total": 0, "items": []}


def test_watchlist_requires_authentication_and_active_product(
    client: TestClient,
) -> None:
    assert client.get("/api/v1/watchlist").status_code == 401
    headers = _consumer_headers(client)
    missing = client.post("/api/v1/watchlist/999999999", headers=headers)
    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "WATCHLIST_PRODUCT_NOT_FOUND"
