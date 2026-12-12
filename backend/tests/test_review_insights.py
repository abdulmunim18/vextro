"""Module 6.5: stored reviews to the public review-insights response."""

from __future__ import annotations

import hashlib
from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.brand import Brand
from app.models.canonical_product import CanonicalProduct
from app.models.category import Category
from app.models.platform import Platform
from app.models.product_listing import ProductListing
from app.models.product_variant import ProductVariant
from app.models.raw_review import RawReview
from app.services import review_nlp_service

REVIEWS = (
    "The camera quality is excellent and I love this phone.",
    "Terrible product, it broke after two days. Waste of money.",
    "Bohat acha phone hai, camera zabardast hai.",
    "Bilkul bekar mobile, paisay zaya ho gaye.",
    "Fast delivery and good packing",
)


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:10]}"


def _product_with_reviews(session: Session, texts: tuple[str, ...]) -> tuple[int, ProductListing]:
    category = Category(name=_unique("Review Category"), slug=_unique("review-category"), is_active=True)
    brand = Brand(name=_unique("Review Brand"), slug=_unique("review-brand"), is_active=True)
    platform = Platform(name=_unique("Shop"), code=_unique("shop"), base_url="https://example.com", is_active=True)
    session.add_all([category, brand, platform])
    session.flush()
    product = CanonicalProduct(
        category_id=category.id,
        brand_id=brand.id,
        name=_unique("Review Phone"),
        slug=_unique("review-phone"),
        model=_unique("RP"),
        is_active=True,
    )
    session.add(product)
    session.flush()
    variant = ProductVariant(canonical_product_id=product.id, ram_gb=8, storage_gb=128, condition="new", is_active=True)
    session.add(variant)
    session.flush()
    listing = ProductListing(
        platform_id=platform.id,
        product_variant_id=variant.id,
        external_id=_unique("listing"),
        title="Review Phone",
        product_url="https://example.com/p",
        current_price=Decimal("50000"),
        currency="PKR",
        is_available=True,
    )
    session.add(listing)
    session.flush()
    for text in texts:
        _add_review(session, listing, text)
    session.commit()
    return product.id, listing


def _add_review(session: Session, listing: ProductListing, text: str) -> None:
    identifier = _unique("review")
    session.add(
        RawReview(
            platform_id=listing.platform_id,
            product_listing_id=listing.id,
            external_review_id=identifier,
            review_fingerprint=hashlib.sha256(identifier.encode()).hexdigest(),
            rating=4,
            review_text=text,
            source_url="https://example.com/r",
        )
    )
    session.commit()


def test_missing_product_and_missing_reviews(client: TestClient, database_session: Session) -> None:
    assert client.get("/api/v1/products/99999999/review-insights").status_code == 404

    product_id, _listing = _product_with_reviews(database_session, ())
    body = client.get(f"/api/v1/products/{product_id}/review-insights").json()
    assert body["status"] == "no_reviews"
    assert body["insight"] is None


def test_english_and_roman_urdu_reviews_are_analyzed(client: TestClient, database_session: Session) -> None:
    product_id, _listing = _product_with_reviews(database_session, (*REVIEWS, "<br>"))
    response = client.get(f"/api/v1/products/{product_id}/review-insights")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "available"
    assert body["review_count"] == len(REVIEWS)  # the markup-only review is skipped
    insight = body["insight"]
    assert sum(insight["percentages"].values()) == 100
    assert insight["prediction_counts"]["positive"] >= 2
    assert insight["prediction_counts"]["negative"] >= 2
    assert insight["models"]["sentiment"]["name"] in {"ensemble", "xlmr", "tfidf"}
    assert "roman_ur" in insight["models"]["sentiment"]["languages"]
    assert insight["aspects_detail"]["quality"]["support"] >= 2
    assert insight["aspects_detail"]["shipping"]["support"] >= 1
    assert insight["aspects_detail"]["durability"]["support"] >= 1
    assert insight["summary"]


def test_the_same_reviews_are_analyzed_once(database_session: Session, monkeypatch) -> None:
    product_id, listing = _product_with_reviews(database_session, REVIEWS[:2])
    calls: list[int] = []

    def analyze(identifier: int, texts: list[str]) -> dict[str, object]:
        calls.append(len(texts))
        return {"models": {"summarizer": {"used": False}}}

    monkeypatch.setattr(review_nlp_service, "analyze_with_saved_models", analyze)
    first = review_nlp_service.analyze_stored_product_reviews(database_session, product_id)
    second = review_nlp_service.analyze_stored_product_reviews(database_session, product_id)
    assert calls == [2]
    assert first["insight"] == second["insight"]

    _add_review(database_session, listing, REVIEWS[2])
    review_nlp_service.analyze_stored_product_reviews(database_session, product_id)
    assert calls == [2, 3]


def test_without_the_summarizer_the_result_is_kept_only_for_a_while(database_session: Session, monkeypatch) -> None:
    product_id, _listing = _product_with_reviews(database_session, REVIEWS[:1])
    calls: list[int] = []

    def analyze(identifier: int, texts: list[str]) -> dict[str, object]:
        calls.append(1)
        return {"models": {"summarizer": {"used": False, "available": False}}}

    monkeypatch.setattr(review_nlp_service, "analyze_with_saved_models", analyze)
    review_nlp_service.analyze_stored_product_reviews(database_session, product_id)
    review_nlp_service.analyze_stored_product_reviews(database_session, product_id)
    assert len(calls) == 1  # the next visit does not classify every review again

    monkeypatch.setattr(review_nlp_service, "_RETRY_SUMMARY_SECONDS", 0)
    review_nlp_service._CACHE.clear()
    review_nlp_service.analyze_stored_product_reviews(database_session, product_id)
    review_nlp_service.analyze_stored_product_reviews(database_session, product_id)
    assert len(calls) == 3  # when the time is up, the summarizer gets another chance
