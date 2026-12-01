from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.canonical_product import CanonicalProduct
from app.models.price_history import PriceHistory
from app.models.product_image import ProductImage
from app.models.product_listing import ProductListing
from app.models.brand import Brand


PLACEHOLDER_IMAGE_URL = (
    "https://placehold.co/900x900/F5F7FB/3157D5?text=Phone"
)
TEST_INGESTION_KEY = "VextroLegacyIngestTestKey2026"
HEADERS = {"X-Ingestion-Key": TEST_INGESTION_KEY}


@pytest.fixture(autouse=True)
def configure_ingestion_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ingestion_api_key", TEST_INGESTION_KEY)


def listing_payload(external_id: str, price: int) -> dict[str, object]:
    return {
        "platform": "PriceOye",
        "external_id": external_id,
        "model": f"Protected Phone {external_id}",
        "product_url": f"https://priceoye.pk/mobiles/{external_id}",
        "price": price,
        "availability": "In Stock",
        "is_available": True,
    }


@pytest.mark.parametrize("headers", [{}, {"X-Ingestion-Key": "wrong-key"}])
def test_ingest_without_the_key_cannot_change_the_catalog(
    client: TestClient,
    database_session: Session,
    headers: dict[str, str],
) -> None:
    """Anyone could once add products and change prices on this route."""

    endpoint = "/api/v1/ingest/priceoye"
    real_id = f"priceoye-protected-{uuid4().hex[:12]}"
    fake_id = f"priceoye-fake-{uuid4().hex[:12]}"
    created = client.post(
        endpoint,
        headers=HEADERS,
        json=listing_payload(real_id, 63495),
    )
    assert created.status_code == 201

    def counts() -> list[int]:
        database_session.expire_all()
        return [
            database_session.query(model).count()
            for model in (CanonicalProduct, ProductListing, PriceHistory)
        ]

    before = counts()

    for payload in (listing_payload(real_id, 99), listing_payload(fake_id, 1)):
        response = client.post(endpoint, headers=headers, json=payload)
        assert response.status_code == 401

    # Even an invalid body gets 401, so nothing about the route is revealed.
    assert client.post(endpoint, headers=headers, json={}).status_code == 401
    assert counts() == before
    listing = database_session.query(ProductListing).filter(
        ProductListing.external_id == real_id
    ).one()
    assert listing.current_price == 63495


def test_ingest_is_closed_when_no_key_is_configured(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ingestion_api_key", None)

    response = client.post(
        "/api/v1/ingest/priceoye",
        headers=HEADERS,
        json=listing_payload(f"priceoye-closed-{uuid4().hex[:12]}", 100),
    )

    assert response.status_code == 503


def test_scraper_ingest_persists_listing_and_product_images(
    client: TestClient,
    database_session: Session,
) -> None:
    """Scraped galleries should be available to catalog API consumers."""

    external_id = f"daraz-image-{uuid4().hex[:12]}"
    image_urls = [
        "https://static-01.daraz.pk/images/test-front.jpg",
        "https://static-01.daraz.pk/images/test-back.jpg",
    ]

    model_name = f"Samsung Image Test Phone {external_id} 8GB RAM 256GB ROM"
    response = client.post(
        "/api/v1/ingest/daraz",
        headers=HEADERS,
        json={
            "platform": "Daraz",
            "external_id": external_id,
            "model": model_name,
            "product_url": (
                f"https://www.daraz.pk/products/{external_id}.html"
            ),
            "price": 54999,
            "availability": "In Stock",
            "is_available": True,
            "image_urls": image_urls,
            "specifications": {
                "ram": "8GB",
                "storage_capacity": "256GB",
                "battery_capacity": "5000 mAh",
            },
        },
    )

    assert response.status_code == 201

    database_session.expire_all()
    listing = database_session.query(ProductListing).filter(
        ProductListing.external_id == external_id
    ).one()
    listing_images = database_session.query(ProductImage).filter(
        ProductImage.listing_id == listing.id
    ).order_by(ProductImage.sort_order).all()
    canonical_images = database_session.query(ProductImage).filter(
        ProductImage.canonical_product_id
        == listing.product_variant.canonical_product_id
    ).order_by(ProductImage.sort_order).all()

    assert [image.image_url for image in listing_images] == image_urls
    assert listing_images[0].is_primary is True
    assert [image.image_url for image in canonical_images] == image_urls
    assert canonical_images[0].is_primary is True
    assert (
        listing.product_variant.canonical_product.specifications["ram"]
        == "8GB"
    )
    assert (
        listing.product_variant.canonical_product.specifications[
            "battery_capacity"
        ]
        == "5000 mAh"
    )
    assert listing.product_variant.ram_gb == 8
    assert listing.product_variant.storage_gb == 256
    brand = database_session.get(
        Brand,
        listing.product_variant.canonical_product.brand_id,
    )
    assert brand is not None
    assert brand.name == "Samsung"


def test_real_scraper_image_replaces_canonical_placeholder(
    client: TestClient,
    database_session: Session,
) -> None:
    """A real marketplace image must become the canonical primary image."""

    external_id = f"priceoye-real-image-{uuid4().hex[:12]}"
    model_name = f"Placeholder Replacement Phone {external_id}"

    create_response = client.post(
        "/api/v1/ingest/priceoye",
        headers=HEADERS,
        json={
            "platform": "PriceOye",
            "external_id": external_id,
            "model": model_name,
            "product_url": f"https://priceoye.pk/mobiles/{external_id}",
            "price": 49999,
            "availability": "In Stock",
            "is_available": True,
            "image_urls": [PLACEHOLDER_IMAGE_URL],
        },
    )
    assert create_response.status_code == 201

    real_image_url = (
        "https://images.priceoye.pk/test-real-phone-500x500.webp"
    )
    update_response = client.post(
        "/api/v1/ingest/priceoye",
        headers=HEADERS,
        json={
            "platform": "PriceOye",
            "external_id": external_id,
            "model": model_name,
            "product_url": f"https://priceoye.pk/mobiles/{external_id}",
            "price": 49999,
            "availability": "In Stock",
            "is_available": True,
            "image_urls": [real_image_url],
        },
    )
    assert update_response.status_code == 201

    database_session.expire_all()
    listing = database_session.query(ProductListing).filter(
        ProductListing.external_id == external_id
    ).one()
    canonical_images = database_session.query(ProductImage).filter(
        ProductImage.canonical_product_id
        == listing.product_variant.canonical_product_id
    ).all()

    assert [image.image_url for image in canonical_images] == [
        real_image_url
    ]
    assert canonical_images[0].is_primary is True


def test_ingest_matches_same_product_across_marketplace_title_variants(
    client: TestClient,
    database_session: Session,
) -> None:
    """Brand prefixes and offer details must not split one product."""

    suffix = uuid4().hex[:10]
    base_title = f"Samsung Galaxy Match {suffix}"

    priceoye_response = client.post(
        "/api/v1/ingest/priceoye",
        headers=HEADERS,
        json={
            "platform": "PriceOye",
            "external_id": f"priceoye-match-{suffix}",
            "model": base_title,
            "brand": "Samsung",
            "product_url": (
                f"https://priceoye.pk/mobiles/samsung/match-{suffix}"
            ),
            "price": 100000,
            "availability": "In Stock",
            "is_available": True,
        },
    )
    assert priceoye_response.status_code == 201

    daraz_response = client.post(
        "/api/v1/ingest/daraz",
        headers=HEADERS,
        json={
            "platform": "Daraz",
            "external_id": f"daraz-match-{suffix}",
            "model": (
                f"Samsung Match {suffix} 8GB RAM 256GB ROM "
                "PTA Approved Official Warranty"
            ),
            "brand": "Samsung",
            "product_url": (
                f"https://www.daraz.pk/products/match-{suffix}.html"
            ),
            "price": 99000,
            "availability": "In Stock",
            "is_available": True,
        },
    )
    assert daraz_response.status_code == 201

    database_session.expire_all()
    listings = database_session.query(ProductListing).filter(
        ProductListing.external_id.in_({
            f"priceoye-match-{suffix}",
            f"daraz-match-{suffix}",
        })
    ).all()

    assert len(listings) == 2
    assert {
        listing.product_variant.canonical_product_id
        for listing in listings
    } == {
        listings[0].product_variant.canonical_product_id,
    }
