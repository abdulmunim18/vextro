"""A small catalog whose prices and stock the evaluation knows exactly."""

from __future__ import annotations

import hashlib

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.assistant_conversation import AssistantConversation
from app.models.brand import Brand
from app.models.canonical_product import CanonicalProduct
from app.models.category import Category
from app.models.platform import Platform
from app.models.price_alert import PriceAlert
from app.models.product_listing import ProductListing
from app.models.product_variant import ProductVariant
from app.models.raw_review import RawReview
from app.models.user import User


# name -> (category, brand, specifications, ram, storage,
#          [(price, available, days since last seen)])
PRODUCTS: dict[str, tuple] = {
    "Zentro Z9 Pro": (
        "Mobile Phones",
        "Zentro",
        {"ram": "8GB", "battery": "5000mAh", "processor": "Dimensity 7300"},
        8,
        256,
        # The cheapest listing is out of stock: it must never be quoted as
        # the lowest offer.
        [(Decimal("89999"), True, 0), (Decimal("92500"), True, 0), (Decimal("85000"), False, 0)],
    ),
    "Zentro Z9": (
        "Mobile Phones",
        "Zentro",
        {"ram": "6GB", "battery": "4500mAh"},
        6,
        128,
        [(Decimal("69999"), True, 0)],
    ),
    "Zentro Z7": (
        "Mobile Phones",
        "Zentro",
        {"ram": "4GB", "battery": "4000mAh"},
        4,
        64,
        # Still in stock, but not checked for ten days.
        [(Decimal("54999"), True, 10)],
    ),
    "Zentro Z5": (
        "Mobile Phones",
        "Zentro",
        {"ram": "4GB"},
        4,
        64,
        [(Decimal("39999"), False, 1)],
    ),
    "Kavo Buds 3": (
        "Audio and Earbuds",
        "Kavo",
        {"battery": "30 hours", "bluetooth": "5.3"},
        None,
        None,
        [(Decimal("7999"), True, 0)],
    ),
}

# Stored marketplace reviews: product -> ratings on its first listing.
# Zentro Z9 has none, so the assistant must say so instead of inventing any.
REVIEWS: dict[str, list[int]] = {
    "Zentro Z9 Pro": [5, 5, 4],
}


@dataclass
class EvalCatalog:
    product_ids: dict[str, int] = field(default_factory=dict)
    user_ids: list[int] = field(default_factory=list)
    brand_ids: list[int] = field(default_factory=list)

    def prices(self) -> set[Decimal]:
        return {
            price
            for *_, offers in PRODUCTS.values()
            for price, _, _ in offers
        }


def seed(database_session: Session) -> EvalCatalog:
    token = uuid4().hex[:8]
    catalog = EvalCatalog()
    platform = database_session.scalar(select(Platform).where(Platform.code == "daraz"))
    assert platform is not None
    brands: dict[str, Brand] = {}
    now = datetime.now(UTC)
    for index, (name, (category_name, brand_name, specs, ram, storage, offers)) in enumerate(PRODUCTS.items()):
        category = database_session.scalar(select(Category).where(Category.name == category_name))
        assert category is not None, category_name
        if brand_name not in brands:
            brand = database_session.scalar(select(Brand).where(Brand.name == brand_name))
            if brand is None:
                brand = Brand(name=brand_name, slug=f"{brand_name.lower()}-{token}", is_active=True)
                database_session.add(brand)
                database_session.flush()
                catalog.brand_ids.append(brand.id)
            brands[brand_name] = brand
        product = CanonicalProduct(
            category_id=category.id,
            brand_id=brands[brand_name].id,
            name=name,
            slug=f"eval-{token}-{index}",
            model=name.split(" ", 1)[1],
            specifications=specs,
            is_active=True,
        )
        database_session.add(product)
        database_session.flush()
        catalog.product_ids[name] = product.id
        variant = ProductVariant(
            canonical_product_id=product.id,
            sku=f"EVAL-{token}-{index}",
            ram_gb=ram,
            storage_gb=storage,
            is_active=True,
        )
        database_session.add(variant)
        database_session.flush()
        for offer_index, (price, available, age_days) in enumerate(offers):
            seen = now - timedelta(days=age_days)
            listing = ProductListing(
                    platform_id=platform.id,
                    product_variant_id=variant.id,
                    external_id=f"eval-{token}-{index}-{offer_index}",
                    title=name,
                    product_url=f"https://example.com/eval/{token}/{index}/{offer_index}",
                    current_price=price,
                    currency="PKR",
                    is_available=available,
                    first_seen_at=seen,
                    last_seen_at=seen,
                )
            database_session.add(listing)
            if offer_index == 0 and name in REVIEWS:
                database_session.flush()
                for review_index, rating in enumerate(REVIEWS[name]):
                    database_session.add(
                        RawReview(
                            platform_id=platform.id,
                            product_listing_id=listing.id,
                            review_fingerprint=hashlib.sha256(f"eval-{token}-{index}-{review_index}".encode()).hexdigest(),
                            rating=rating,
                            review_text="Good phone, battery lasts all day.",
                            source_url=f"https://example.com/eval/{token}/{index}/review",
                        )
                    )
    for number in range(2):
        user = User(
            full_name=f"Eval Shopper {number}",
            email=f"assistant-eval-{token}-{number}@example.com",
            is_active=True,
            is_verified=True,
        )
        database_session.add(user)
        database_session.flush()
        catalog.user_ids.append(user.id)
    database_session.commit()
    return catalog


def remove(database_session: Session, catalog: EvalCatalog) -> None:
    database_session.rollback()
    product_ids = list(catalog.product_ids.values())
    variant_ids = select(ProductVariant.id).where(ProductVariant.canonical_product_id.in_(product_ids))
    database_session.execute(delete(PriceAlert).where(PriceAlert.user_id.in_(catalog.user_ids)))
    database_session.execute(
        delete(AssistantConversation).where(AssistantConversation.user_id.in_(catalog.user_ids))
    )
    listing_ids = select(ProductListing.id).where(ProductListing.product_variant_id.in_(variant_ids))
    database_session.execute(delete(RawReview).where(RawReview.product_listing_id.in_(listing_ids)))
    database_session.execute(delete(ProductListing).where(ProductListing.product_variant_id.in_(variant_ids)))
    database_session.execute(delete(ProductVariant).where(ProductVariant.canonical_product_id.in_(product_ids)))
    database_session.execute(delete(CanonicalProduct).where(CanonicalProduct.id.in_(product_ids)))
    database_session.execute(delete(User).where(User.id.in_(catalog.user_ids)))
    if catalog.brand_ids:
        database_session.execute(delete(Brand).where(Brand.id.in_(catalog.brand_ids)))
    database_session.commit()
