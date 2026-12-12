"""Read the catalog and shopping actions used for recommendations.

Actions come from `user_events`, saved products and active price alerts.
Marketplace reviews and community ratings are not an account's history.
"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import String, and_, cast, func, literal, null, select, union_all
from sqlalchemy.orm import Session

from app.models.brand import Brand
from app.models.canonical_product import CanonicalProduct
from app.models.category import Category
from app.models.consumer_watchlist_item import ConsumerWatchlistItem
from app.models.price_alert import PriceAlert
from app.models.product_listing import ProductListing
from app.models.product_variant import ProductVariant
from app.models.user_event import UserEvent

LOOKBACK_DAYS = 180
_INTERACTION_TYPES = {
    "product_view": "view",
    "compare": "compare",
    "outbound_click": "click",
    "search": "search",
    "watch": "wishlist",
    "alert": "wishlist",
}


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


def list_recommendation_catalog(
    database_session: Session,
    product_ids: list[int] | None = None,
) -> list[dict[str, object]]:
    """Return eligible catalog fields. A missing price stays missing.

    ``product_ids`` limits the rows to those products, for callers (such as
    the shopping assistant) that rank a candidate list they already filtered.
    """

    statement = recommendation_catalog_statement()
    if product_ids is not None:
        statement = statement.where(CanonicalProduct.id.in_(product_ids))
    rows = []
    for row in database_session.execute(statement).mappings():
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


def recorded_actions_statement(since: datetime):
    """Every account's actions since `since`: events, saved products, alerts."""

    events = select(
        UserEvent.user_id.label("user_id"),
        UserEvent.canonical_product_id.label("product_id"),
        UserEvent.event_type.label("kind"),
        UserEvent.search_query.label("query"),
        UserEvent.created_at.label("timestamp"),
    ).where(UserEvent.created_at >= since)
    saved = select(
        ConsumerWatchlistItem.user_id,
        ConsumerWatchlistItem.canonical_product_id,
        literal("watch"),
        cast(null(), String),
        ConsumerWatchlistItem.created_at,
    ).where(ConsumerWatchlistItem.created_at >= since)
    alerts = (
        select(
            PriceAlert.user_id,
            func.coalesce(PriceAlert.canonical_product_id, ProductVariant.canonical_product_id),
            literal("alert"),
            cast(null(), String),
            PriceAlert.created_at,
        )
        .outerjoin(ProductListing, ProductListing.id == PriceAlert.listing_id)
        .outerjoin(ProductVariant, ProductVariant.id == ProductListing.product_variant_id)
        .where(PriceAlert.is_active.is_(True), PriceAlert.created_at >= since)
    )
    return union_all(events, saved, alerts)


def list_recorded_interactions(
    database_session: Session,
    *,
    now: datetime | None = None,
) -> list[dict[str, object]]:
    """Actions of the last 180 days. A search carries `query` instead of a product."""

    since = (now or datetime.now(timezone.utc)) - timedelta(days=LOOKBACK_DAYS)
    rows: list[dict[str, object]] = []
    for row in database_session.execute(recorded_actions_statement(since)).mappings():
        kind = _INTERACTION_TYPES[row["kind"]]
        record: dict[str, object] = {
            "user_id": int(row["user_id"]),
            "interaction_type": kind,
            "timestamp": row["timestamp"],
        }
        if kind == "search":
            record["query"] = row["query"]
        elif row["product_id"] is None:
            continue
        else:
            record["product_id"] = int(row["product_id"])
        rows.append(record)
    return rows
