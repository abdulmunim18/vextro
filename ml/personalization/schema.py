"""Tables and columns for module 6.6 data preparation.

The catalog names are the SQLAlchemy models in this workspace. The event
names are the places the personalization module could read interactions
from. ``user_events`` is a model (views, searches, comparisons and store
clicks); the others are not tables in the current models or migrations.
"""

from __future__ import annotations

PRODUCT_COLUMNS: tuple[str, ...] = (
    "product_id",
    "product_name",
    "category",
    "brand",
    "description",
    "specifications",
    "price",
    "currency",
    "source",
)

INTERACTION_COLUMNS: tuple[str, ...] = (
    "user_id",
    "product_id",
    "interaction_type",
    "timestamp",
    "source",
)

CATALOG_TABLES: dict[str, str] = {
    "users": "users",
    "products": "canonical_products",
    "categories": "categories",
    "brands": "brands",
    "descriptions": "canonical_products",
    "specifications": "canonical_products",
    "variants": "product_variants",
    "prices": "product_listings",
}

# Planned in the database table map. The inventory reports which of these exist.
PLANNED_EVENT_TABLES: tuple[str, ...] = (
    "user_events",
    "user_preferences",
    "watchlists",
    "saved_comparisons",
    "saved_comparison_items",
    "recommendation_results",
    "product_views",
    "product_clicks",
    "search_history",
    "wishlist_items",
    "cart_items",
    "purchases",
    "orders",
)

# Real tables that must not be relabeled as views, clicks, or purchases.
RELATED_BUT_DIFFERENT: dict[str, str] = {
    "price_alerts": "A user saved a target price. This is not a product view or a wishlist.",
    "sales_records": "An SME sales-import row. It has no consumer user id.",
    "raw_reviews": "A marketplace review. The reviewer is not a VEXTRO user account.",
    "community_opinions": "A guide-site opinion with a display name, not a user id.",
    "assistant_messages": "Assistant conversation text. It is not a search-history table.",
    "competitor_watchlists": "An SME competitor monitor. It is not a consumer wishlist.",
}

PUBLIC_SOURCE = "amazon_reviews_2023_cell_phones"
VEXTRO_SOURCE = "vextro_database"
REVIEW_INTERACTION = "review"
PURCHASE_INTERACTION = "verified_purchase"
VIEW_INTERACTION = "view"
