from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.brand import Brand
from app.models.canonical_product import CanonicalProduct
from app.models.category import Category
from app.models.platform import Platform
from app.models.product_listing import ProductListing
from app.models.product_variant import ProductVariant
from app.models.raw_review import RawReview
from app.models.seller import Seller
from app.schemas.reviews import ReviewBatchInput, ReviewInput
from app.services.review_normalization import (
    build_review_fingerprint,
    normalize_review_text,
)


TEST_INGESTION_KEY = "VextroReviewTestKey2026Secure"
TEST_PASSWORD = "StrongPassword123!"


@pytest.fixture(autouse=True)
def configure_ingestion_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        settings,
        "ingestion_api_key",
        TEST_INGESTION_KEY,
    )


def unique(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12]}"


def ingestion_headers(key: str = TEST_INGESTION_KEY) -> dict[str, str]:
    return {"X-Ingestion-Key": key}


def authenticated_headers(client: TestClient) -> dict[str, str]:
    email = f"{unique('review-user')}@example.com"
    register = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Review Test User",
            "email": email,
            "password": TEST_PASSWORD,
            "account_type": "consumer",
        },
    )
    assert register.status_code == 202
    verify = client.post(
        "/api/v1/auth/verify-email",
        json={"email": email, "otp": "123456"},
    )
    assert verify.status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": TEST_PASSWORD},
    )
    assert login.status_code == 200
    return {
        "Authorization": f"Bearer {login.json()['access_token']}"
    }


def create_review_listing(
    database_session: Session,
    *,
    platform_code: str = "daraz",
) -> tuple[CanonicalProduct, ProductListing, Seller]:
    platform = database_session.scalar(
        select(Platform).where(Platform.code == platform_code)
    )
    assert platform is not None
    category = Category(
        name=unique("Review Category"),
        slug=unique("review-category").lower(),
    )
    brand = Brand(
        name=unique("Review Brand"),
        slug=unique("review-brand").lower(),
    )
    database_session.add_all([category, brand])
    database_session.flush()
    product = CanonicalProduct(
        category_id=category.id,
        brand_id=brand.id,
        name=unique("Review Phone"),
        slug=unique("review-phone").lower(),
        model=unique("RVW"),
        specifications={},
        is_active=True,
    )
    database_session.add(product)
    database_session.flush()
    variant = ProductVariant(
        canonical_product_id=product.id,
        sku=unique("REVIEW-SKU"),
        condition="new",
        variant_attributes={},
        is_active=True,
    )
    seller = Seller(
        platform_id=platform.id,
        external_seller_id=unique("review-seller"),
        name=unique("Review Seller"),
        rating=Decimal("4.70"),
        review_count=100,
        is_verified=True,
        is_active=True,
    )
    database_session.add_all([variant, seller])
    database_session.flush()
    listing = ProductListing(
        platform_id=platform.id,
        product_variant_id=variant.id,
        seller_id=seller.id,
        external_id=unique("review-listing"),
        title="Review Test Listing",
        product_url="https://www.daraz.pk/products/review-test.html",
        current_price=Decimal("100000.00"),
        currency="PKR",
        rating=Decimal("4.00"),
        review_count=3,
        is_available=True,
        raw_payload={},
    )
    database_session.add(listing)
    database_session.commit()
    return product, listing, seller


def build_batch(listing: ProductListing) -> dict:
    return {
        "platform_code": "daraz",
        "external_listing_id": listing.external_id,
        "source_url": listing.product_url,
        "reviews": [
            {
                "external_review_id": "external-review-1",
                "reviewer_external_id": "buyer-1",
                "reviewer_display_name": "  Sanitized   Buyer  ",
                "rating": 5,
                "review_text": "<p>Excellent&nbsp;phone!</p>",
                "reviewed_at": "2026-03-01T00:00:00Z",
                "verified_purchase": True,
                "helpful_count": 2,
                "raw_metadata": {"source_page": 1},
            },
            {
                "external_review_id": "external-review-2",
                "rating": 4,
                "review_text": None,
                "reviewed_at": "2026-03-02",
                "verified_purchase": None,
            },
            {
                "reviewer_display_name": "Unicode Reviewer",
                "rating": 3,
                "review_text": "پیکنگ\u00a0اچھی تھی ❤️",
                "reviewed_at": "2026-03-03T00:00:00+05:00",
                "verified_purchase": False,
            },
        ],
    }


def test_review_validation_and_normalization_boundaries() -> None:
    valid = ReviewInput.model_validate(
        {
            "rating": 5,
            "review_text": " <b>Battery!!!</b>\u2003VERY BAD ",
            "reviewed_at": "2026-03-31",
            "verified_purchase": True,
            "helpful_count": 0,
        }
    )
    assert valid.review_text == "Battery!!! VERY BAD"
    assert valid.reviewed_at is not None
    assert valid.reviewed_at.tzinfo is not None

    for invalid_rating in (0, 6, -1, 4.5, "5", True):
        with pytest.raises(ValidationError):
            ReviewInput.model_validate({"rating": invalid_rating})

    with pytest.raises(ValidationError):
        ReviewInput.model_validate(
            {"rating": 5, "reviewed_at": "not-a-date"}
        )
    with pytest.raises(ValidationError):
        ReviewInput.model_validate(
            {"rating": 5, "review_text": "x" * 10_001}
        )
    with pytest.raises(ValidationError):
        ReviewInput.model_validate(
            {"rating": 5, "verified_purchase": "yes"}
        )
    with pytest.raises(ValidationError):
        ReviewInput.model_validate(
            {"rating": 5, "helpful_count": -1}
        )

    assert normalize_review_text(" \n\t ") is None


def test_review_batch_is_bounded() -> None:
    with pytest.raises(ValidationError):
        ReviewBatchInput.model_validate(
            {
                "platform_code": "daraz",
                "external_listing_id": "listing",
                "source_url": "https://www.daraz.pk/product",
                "reviews": [{"rating": 5}] * 101,
            }
        )


def test_fallback_fingerprint_is_stable() -> None:
    review = ReviewInput.model_validate(
        {
            "rating": 5,
            "reviewer_display_name": "Same Reviewer",
            "review_text": "Same text",
            "reviewed_at": "2026-03-01",
        }
    )
    kwargs = {
        "platform_code": "priceoye",
        "listing_external_id": "same-listing",
        "external_review_id": None,
        "reviewer_external_id": review.reviewer_external_id,
        "reviewer_display_name": review.reviewer_display_name,
        "rating": review.rating,
        "review_text": review.review_text,
        "reviewed_at": review.reviewed_at,
    }
    assert build_review_fingerprint(**kwargs) == build_review_fingerprint(
        **kwargs
    )
    assert len(build_review_fingerprint(**kwargs)) == 64


@pytest.mark.parametrize(
    "headers",
    [{}, ingestion_headers("wrong-key")],
)
def test_review_ingestion_requires_key(
    client: TestClient,
    headers: dict[str, str],
) -> None:
    response = client.post(
        "/api/v1/internal/acquisition/reviews",
        headers=headers,
        json={
            "platform_code": "daraz",
            "external_listing_id": "missing",
            "source_url": "https://www.daraz.pk/product",
            "reviews": [{"rating": 5}],
        },
    )
    assert response.status_code == 401


def test_unknown_listing_is_rejected_without_orphan(
    client: TestClient,
    database_session: Session,
) -> None:
    before = database_session.scalar(select(func.count(RawReview.id)))
    response = client.post(
        "/api/v1/internal/acquisition/reviews",
        headers=ingestion_headers(),
        json={
            "platform_code": "daraz",
            "external_listing_id": unique("missing"),
            "source_url": "https://www.daraz.pk/product",
            "reviews": [{"rating": 5}],
        },
    )
    assert response.status_code == 404
    database_session.expire_all()
    after = database_session.scalar(select(func.count(RawReview.id)))
    assert after == before


def test_review_end_to_end_deduplication_association_and_read_api(
    client: TestClient,
    database_session: Session,
) -> None:
    product, listing, seller = create_review_listing(database_session)
    payload = build_batch(listing)

    first = client.post(
        "/api/v1/internal/acquisition/reviews",
        headers=ingestion_headers(),
        json=payload,
    )
    assert first.status_code == 200
    assert first.json()["created_count"] == 3
    assert first.json()["duplicate_count"] == 0
    assert first.json()["seller_id"] == seller.id

    second = client.post(
        "/api/v1/internal/acquisition/reviews",
        headers=ingestion_headers(),
        json=payload,
    )
    assert second.status_code == 200
    assert second.json()["created_count"] == 0
    assert second.json()["duplicate_count"] == 3

    database_session.expire_all()
    saved = list(
        database_session.scalars(
            select(RawReview)
            .where(RawReview.product_listing_id == listing.id)
            .order_by(RawReview.id)
        ).all()
    )
    assert len(saved) == 3
    assert all(review.seller_id == seller.id for review in saved)
    assert all(review.platform_id == listing.platform_id for review in saved)
    assert saved[0].review_text == "Excellent phone!"
    assert saved[1].review_text is None

    # Read endpoints are public now; no Authorization header required.
    first_page = client.get(
        f"/api/v1/products/{product.id}/reviews",
        params={"page": 1, "page_size": 2},
    )
    assert first_page.status_code == 200
    body = first_page.json()
    assert body["total"] == 3
    assert body["total_pages"] == 2
    assert body["average_rating"] == 4.0
    assert body["rating_distribution"] == {
        "1": 0,
        "2": 0,
        "3": 1,
        "4": 1,
        "5": 1,
    }
    assert len(body["items"]) == 2
    assert all(item["seller_id"] == seller.id for item in body["items"])

    second_page = client.get(
        f"/api/v1/products/{product.id}/reviews",
        params={"page": 2, "page_size": 2},
    )
    assert second_page.status_code == 200
    assert len(second_page.json()["items"]) == 1


def test_review_read_api_is_public(
    client: TestClient,
    database_session: Session,
) -> None:
    """Anonymous shoppers can read reviews and review-analysis.

    The endpoints used to require login. Reviews now sit alongside
    prices and listings as public product intelligence; only the
    mutating ``review-analysis/run`` action stays behind auth.
    """

    product, _listing, _seller = create_review_listing(database_session)

    reviews_response = client.get(
        f"/api/v1/products/{product.id}/reviews",
    )
    assert reviews_response.status_code == 200

    analysis_response = client.get(
        f"/api/v1/products/{product.id}/review-analysis",
    )
    assert analysis_response.status_code == 200


def test_review_ingestion_refreshes_listing_aggregate(
    client: TestClient,
    database_session: Session,
) -> None:
    """Ingesting a review batch updates product_listings.rating/count.

    Before this landed, ``product_listings.rating`` and ``review_count``
    stayed on whatever value the listing carried at creation time, so
    catalog cards showed "★ 0.0 (0 reviews)" for listings that actually
    had scraped reviews sitting in ``raw_reviews``.
    """

    _product, listing, _seller = create_review_listing(database_session)

    # ``build_batch`` uses hardcoded external_review_id values that
    # collide with the earlier e2e test's inserts under the
    # (platform_id, external_review_id) unique constraint, so we need
    # our own batch with test-scoped ids for this listing.
    unique_batch = {
        "platform_code": "daraz",
        "external_listing_id": listing.external_id,
        "source_url": listing.product_url,
        "reviews": [
            {
                "external_review_id": f"agg-{listing.id}-r1",
                "rating": 5,
                "review_text": "Great phone",
                "reviewed_at": "2026-03-01T00:00:00Z",
                "verified_purchase": True,
            },
            {
                "external_review_id": f"agg-{listing.id}-r2",
                "rating": 4,
                "review_text": "Solid choice",
                "reviewed_at": "2026-03-02T00:00:00Z",
                "verified_purchase": True,
            },
            {
                "external_review_id": f"agg-{listing.id}-r3",
                "rating": 3,
                "review_text": "It works",
                "reviewed_at": "2026-03-03T00:00:00Z",
                "verified_purchase": False,
            },
        ],
    }

    response = client.post(
        "/api/v1/internal/acquisition/reviews",
        headers=ingestion_headers(),
        json=unique_batch,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["created_count"] == 3, body

    database_session.expire_all()
    raw_review_rows = list(
        database_session.scalars(
            select(RawReview)
            .where(RawReview.product_listing_id == listing.id)
        ).all()
    )
    assert len(raw_review_rows) == 3, [
        row.rating for row in raw_review_rows
    ]

    refreshed = database_session.get(ProductListing, listing.id)
    assert refreshed is not None
    # Batch has three reviews with ratings 5, 4, 3 -> average 4.0.
    assert refreshed.review_count == 3, refreshed.review_count
    assert float(refreshed.rating) == 4.0, float(refreshed.rating)


def test_review_read_rejects_listing_from_another_product(
    client: TestClient,
    database_session: Session,
) -> None:
    first_product, _first_listing, _seller = create_review_listing(
        database_session
    )
    _other_product, other_listing, _other_seller = create_review_listing(
        database_session,
        platform_code="priceoye",
    )
    # No auth needed; the listing-vs-product check still returns 404.
    response = client.get(
        f"/api/v1/products/{first_product.id}/reviews",
        params={"listing_id": other_listing.id},
    )
    assert response.status_code == 404


def test_a_store_publishing_judgeme_reviews_can_deliver_them(
    client: TestClient,
    database_session: Session,
) -> None:
    """Friends Home's product pages carry Judge.me reviews of the product."""

    product, listing, _seller = create_review_listing(
        database_session, platform_code="friendshome"
    )
    payload = {
        "platform_code": "friendshome",
        "external_listing_id": listing.external_id,
        "source_url": "https://friendshome.pk/products/review-test",
        "reviews": [
            {
                "external_review_id": "43ef2d83-4f35-4715-8020-6f0b445f908c",
                "reviewer_display_name": "Umer",
                "rating": 5,
                "review_text": "Excellent product, exceptional service.",
                "reviewed_at": "2026-01-13T14:24:31+00:00",
                "verified_purchase": True,
                "helpful_count": 0,
                "raw_metadata": {"source_position": 1, "review_app": "judge.me"},
            }
        ],
    }

    response = client.post(
        "/api/v1/internal/acquisition/reviews",
        headers=ingestion_headers(),
        json=payload,
    )

    assert response.status_code == 200, response.text
    assert response.json()["created_count"] == 1
    read = client.get(f"/api/v1/products/{product.id}/reviews")
    assert [item["platform_code"] for item in read.json()["items"]] == ["friendshome"]


def test_same_review_with_a_shifted_date_is_not_stored_twice(
    client: TestClient,
    database_session: Session,
) -> None:
    """PriceOye shows one review 1-3 days apart on different crawls.

    The fingerprint includes the date, so each shift used to add a new row,
    which review-risk then flagged as copied text.
    """

    _product, listing, _seller = create_review_listing(
        database_session, platform_code="priceoye"
    )

    def post(name: str, day: str) -> dict:
        response = client.post(
            "/api/v1/internal/acquisition/reviews",
            headers=ingestion_headers(),
            json={
                "platform_code": "priceoye",
                "external_listing_id": listing.external_id,
                "source_url": "https://priceoye.pk/test-shifted-review",
                "reviews": [{
                    "reviewer_display_name": name,
                    "rating": 5,
                    "review_text": "Original product, delivered next day.",
                    "reviewed_at": f"{day}T00:00:00Z",
                }],
            },
        )
        assert response.status_code == 200, response.text
        return response.json()

    first = post("Asif Sami", "2026-10-12")
    assert first["created_count"] == 1
    shifted = post("ASIF SAMI", "2026-10-14")
    assert (shifted["created_count"], shifted["duplicate_count"]) == (0, 1)
    assert shifted["items"][0]["id"] == first["items"][0]["id"]
    # Beyond three days, or from another reviewer, it is another review.
    assert post("Asif Sami", "2026-10-16")["created_count"] == 1
    assert post("Saad Rehman", "2026-10-12")["created_count"] == 1

    database_session.expire_all()
    stored = database_session.scalar(
        select(func.count(RawReview.id)).where(
            RawReview.product_listing_id == listing.id
        )
    )
    assert stored == 3


def test_misread_priceoye_rating_is_corrected_in_place(
    client: TestClient,
    database_session: Session,
) -> None:
    """Rows stored before the star fix get the right rating on the next crawl.

    The old parser counted empty stars too, so every review was stored as 5
    stars. A review read by the fixed parser carries rating_source; the stored
    row keeps its id and gets the new rating and fingerprint.
    """

    _product, listing, _seller = create_review_listing(
        database_session, platform_code="priceoye"
    )

    def post(rating: int, day: str, metadata: dict) -> dict:
        response = client.post(
            "/api/v1/internal/acquisition/reviews",
            headers=ingestion_headers(),
            json={
                "platform_code": "priceoye",
                "external_listing_id": listing.external_id,
                "source_url": "https://priceoye.pk/test-star-fix",
                "reviews": [{
                    "reviewer_display_name": "Hamza",
                    "rating": rating,
                    "review_text": "Bluetooth unlock does not work for me.",
                    "reviewed_at": f"{day}T00:00:00Z",
                    "raw_metadata": metadata,
                }],
            },
        )
        assert response.status_code == 200, response.text
        return response.json()

    old = post(5, "2026-10-06", {})
    fixed = post(3, "2026-10-07", {"rating_source": "filled_stars"})
    assert fixed["created_count"] == 0
    assert fixed["items"][0]["id"] == old["items"][0]["id"]
    again = post(3, "2026-10-07", {"rating_source": "filled_stars"})
    assert (again["created_count"], again["items"][0]["id"]) == (0, old["items"][0]["id"])

    database_session.expire_all()
    rows = list(database_session.scalars(
        select(RawReview).where(RawReview.product_listing_id == listing.id)
    ).all())
    assert len(rows) == 1
    assert rows[0].rating == 3
    assert rows[0].raw_metadata["rating_corrected_from"] == 5
    refreshed = database_session.get(ProductListing, listing.id)
    assert float(refreshed.rating) == 3.0


def test_review_reads_can_be_limited_to_one_store(
    client: TestClient,
    database_session: Session,
) -> None:
    """A product sold on two stores: each store's reviews can be read on
    their own, so a store with many reviews does not push another store's
    off the first page. Without platform_code both stores are returned."""

    product, daraz_listing, _seller = create_review_listing(database_session)
    priceoye = database_session.scalar(select(Platform).where(Platform.code == "priceoye"))
    priceoye_listing = ProductListing(
        platform_id=priceoye.id,
        product_variant_id=daraz_listing.product_variant_id,
        external_id=unique("priceoye-listing"),
        title="PriceOye Review Test Listing",
        product_url="https://priceoye.pk/mobiles/review-test",
        current_price=Decimal("99000.00"),
        currency="PKR",
        is_available=True,
        raw_payload={},
    )
    database_session.add(priceoye_listing)
    database_session.commit()

    # Review ids are global per store, and other tests here send
    # build_batch()'s fixed ids; fresh ids keep this test independent.
    daraz_batch = build_batch(daraz_listing)
    for review in daraz_batch["reviews"]:
        if review.get("external_review_id"):
            review["external_review_id"] = unique("daraz-review")
    assert client.post(
        "/api/v1/internal/acquisition/reviews",
        headers=ingestion_headers(),
        json=daraz_batch,
    ).status_code == 200
    assert client.post(
        "/api/v1/internal/acquisition/reviews",
        headers=ingestion_headers(),
        json={
            "platform_code": "priceoye",
            "external_listing_id": priceoye_listing.external_id,
            "source_url": priceoye_listing.product_url,
            "reviews": [
                {
                    "external_review_id": unique("priceoye-review"),
                    "reviewer_display_name": "PriceOye Buyer",
                    "rating": 1,
                    "review_text": "Phone arrived late but works",
                    "reviewed_at": "2026-03-10T00:00:00Z",
                }
            ],
        },
    ).status_code == 200

    url = f"/api/v1/products/{product.id}"
    both = client.get(f"{url}/reviews").json()
    assert both["total"] == 4

    daraz = client.get(f"{url}/reviews", params={"platform_code": "daraz"}).json()
    assert daraz["total"] == 3
    assert {item["platform_code"] for item in daraz["items"]} == {"daraz"}
    assert daraz["average_rating"] == 4.0
    assert daraz["rating_distribution"]["1"] == 0

    only_priceoye = client.get(f"{url}/reviews", params={"platform_code": "priceoye"}).json()
    assert only_priceoye["total"] == 1
    assert only_priceoye["rating_distribution"]["1"] == 1
    assert [item["platform_code"] for item in only_priceoye["items"]] == ["priceoye"]

    analysis_all = client.get(f"{url}/review-analysis").json()
    analysis_daraz = client.get(f"{url}/review-analysis", params={"platform_code": "daraz"}).json()
    analysis_priceoye = client.get(f"{url}/review-analysis", params={"platform_code": "priceoye"}).json()
    assert analysis_all["total_reviews"] == 4
    assert analysis_daraz["total_reviews"] == 3
    assert analysis_priceoye["total_reviews"] == 1
    daraz_ids = {item["id"] for item in daraz["items"]}
    assert {item["review_id"] for item in analysis_daraz["reviews"]} <= daraz_ids
    assert analysis_daraz["analyzed_reviews"] + analysis_priceoye["analyzed_reviews"] == analysis_all["analyzed_reviews"]

    unknown = client.get(f"{url}/reviews", params={"platform_code": "no-such-store"})
    assert unknown.status_code == 200
    assert unknown.json()["total"] == 0
    assert client.get(f"{url}/reviews", params={"platform_code": ""}).status_code == 422
