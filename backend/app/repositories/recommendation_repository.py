"""Read the existing catalog for recommendations.

This repository does not create a user, product, or interaction table.
`list_recorded_interactions` stays empty until the backend owner adds the
interaction table proposed in `ml/personalization/PROPOSED_INTERACTIONS.md`.
Marketplace reviews and community ratings are not this account's history.
"""

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.models.brand import Brand
from app.models.canonical_product import CanonicalProduct
from app.models.category import Category
from app.models.product_listing import ProductListing
from app.models.product_variant import ProductVariant


def recommendation_catalog_statement():
    """Active canonical products with category, brand, and the lowest available price."""

    available_listing = and_(
        ProductListing.is_available.is_(True),
        ProductVariant.is_active.is_(True),
    )
    return (
        select(
            CanonicalProduct.id.label("product_id"),
            CanonicalProduct.name.label("product_name"),
            CanonicalProduct.description.label("description"),
            CanonicalProduct.specifications.label("specifications"),
            CanonicalProduct.is_active.label("is_active"),
            Category.name.label("category"),
            Brand.name.label("brand"),
            func.min(ProductListing.current_price).filter(available_listing).label("price"),
            func.count(ProductVariant.id).label("variant_count"),
            func.bool_or(available_listing).label("available_flag"),
        )
        .join(Category, Category.id == CanonicalProduct.category_id)
        .outerjoin(Brand, Brand.id == CanonicalProduct.brand_id)
        .outerjoin(
            ProductVariant,
            ProductVariant.canonical_product_id == CanonicalProduct.id,
        )
        .outerjoin(
            ProductListing,
            ProductListing.product_variant_id == ProductVariant.id,
        )
        .where(CanonicalProduct.is_active.is_(True))
        .group_by(
            CanonicalProduct.id,
            CanonicalProduct.name,
            CanonicalProduct.description,
            CanonicalProduct.specifications,
            CanonicalProduct.is_active,
            Category.name,
            Brand.name,
        )
        .order_by(CanonicalProduct.id)
    )


def list_recommendation_catalog(database_session: Session) -> list[dict[str, object]]:
    """Return eligible catalog fields. A missing price stays missing."""

    rows = []
    for row in database_session.execute(recommendation_catalog_statement()).mappings():
        variant_count = int(row["variant_count"] or 0)
        price = row["price"]
        rows.append(
            {
                "product_id": int(row["product_id"]),
                "product_name": row["product_name"],
                "description": row["description"],
                "specifications": row["specifications"] or None,
                "category": row["category"],
                "brand": row["brand"],
                "price": None if price is None else float(price),
                "is_active": bool(row["is_active"]),
                "is_available": True if variant_count == 0 else bool(row["available_flag"]),
            }
        )
    return rows


def list_recorded_interactions(database_session: Session) -> list[dict[str, object]]:
    """Return stored consumer interactions.

    No such table exists. The argument is unused on purpose: this function is
    the place to read `user_product_interactions` after that migration is
    added by the backend owner. It must not read `raw_reviews`.
    """

    del database_session
    return []
