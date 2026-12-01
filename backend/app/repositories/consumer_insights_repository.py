"""Read-only queries behind the consumer workspace."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from app.models.brand import Brand
from app.models.canonical_product import CanonicalProduct
from app.models.category import Category
from app.models.consumer_watchlist_item import ConsumerWatchlistItem
from app.models.platform import Platform
from app.models.price_alert import PriceAlert
from app.models.price_history import PriceHistory
from app.models.product_listing import ProductListing
from app.models.product_variant import ProductVariant
from app.models.seller import Seller


@dataclass(frozen=True)
class CatalogProduct:
    """An active catalog product with its category and brand names."""

    product: CanonicalProduct
    category_name: str | None
    category_slug: str | None
    brand_name: str | None


@dataclass(frozen=True)
class CatalogOffer:
    """One marketplace offer of a catalog product."""

    listing: ProductListing
    product_id: int
    platform_name: str
    platform_code: str


@dataclass(frozen=True)
class AlertTarget:
    """A price alert, and the product and listing it points to."""

    alert: PriceAlert
    product_id: int | None
    listing: ProductListing | None


@dataclass(frozen=True)
class PriceDropRecord:
    """One price-history row that is lower than the row before it."""

    history_id: int
    product_id: int
    platform_id: int
    platform_name: str
    platform_code: str
    seller_id: int | None
    seller_name: str | None
    old_price: Decimal
    new_price: Decimal
    currency: str
    captured_at: datetime
    is_current: bool


@dataclass(frozen=True)
class MarketplaceOverview:
    """Catalog totals of one marketplace."""

    platform: Platform
    listings: int
    available_listings: int
    products: int
    rated_listings: int
    average_discount: Decimal | None
    last_checked_at: datetime | None


class ConsumerInsightsRepository:
    """Read the records the consumer screens are calculated from."""

    @staticmethod
    def list_watchlist_items(
        database_session: Session,
        *,
        user_id: int,
    ) -> list[ConsumerWatchlistItem]:
        """Return the products a consumer saved, newest first."""

        return list(
            database_session.scalars(
                select(ConsumerWatchlistItem)
                .where(ConsumerWatchlistItem.user_id == user_id)
                .order_by(
                    ConsumerWatchlistItem.created_at.desc(),
                    ConsumerWatchlistItem.id.desc(),
                )
            )
        )

    @staticmethod
    def list_alert_targets(
        database_session: Session,
        *,
        user_id: int,
    ) -> list[AlertTarget]:
        """Return a consumer's alerts with the product each one watches."""

        rows = database_session.execute(
            select(
                PriceAlert,
                func.coalesce(
                    PriceAlert.canonical_product_id,
                    ProductVariant.canonical_product_id,
                ),
                ProductListing,
            )
            .outerjoin(
                ProductListing,
                ProductListing.id == PriceAlert.listing_id,
            )
            .outerjoin(
                ProductVariant,
                ProductVariant.id == ProductListing.product_variant_id,
            )
            .where(PriceAlert.user_id == user_id)
            .order_by(
                PriceAlert.created_at.desc(),
                PriceAlert.id.desc(),
            )
        ).all()

        return [
            AlertTarget(alert=alert, product_id=product_id, listing=listing)
            for alert, product_id, listing in rows
        ]

    @staticmethod
    def get_products(
        database_session: Session,
        product_ids: Sequence[int],
    ) -> dict[int, CatalogProduct]:
        """Return active products by ID."""

        if not product_ids:
            return {}

        rows = database_session.execute(
            select(
                CanonicalProduct,
                Category.name,
                Category.slug,
                Brand.name,
            )
            .join(Category, Category.id == CanonicalProduct.category_id)
            .outerjoin(Brand, Brand.id == CanonicalProduct.brand_id)
            .where(
                CanonicalProduct.id.in_(product_ids),
                CanonicalProduct.is_active.is_(True),
            )
        ).all()

        return {
            product.id: CatalogProduct(
                product=product,
                category_name=category_name,
                category_slug=category_slug,
                brand_name=brand_name,
            )
            for product, category_name, category_slug, brand_name in rows
        }

    @staticmethod
    def list_offers(
        database_session: Session,
        *,
        product_ids: Sequence[int],
        platform_codes: Sequence[str],
    ) -> list[CatalogOffer]:
        """Return every offer of the products, cheapest first."""

        if not product_ids:
            return []

        statement = (
            select(
                ProductListing,
                ProductVariant.canonical_product_id,
                Platform.name,
                Platform.code,
            )
            .join(
                ProductVariant,
                ProductVariant.id == ProductListing.product_variant_id,
            )
            .join(Platform, Platform.id == ProductListing.platform_id)
            .where(
                ProductVariant.canonical_product_id.in_(product_ids),
                ProductVariant.is_active.is_(True),
                Platform.is_active.is_(True),
            )
            .order_by(
                ProductListing.current_price.asc(),
                ProductListing.id.asc(),
            )
        )

        if platform_codes:
            statement = statement.where(Platform.code.in_(platform_codes))

        return [
            CatalogOffer(
                listing=listing,
                product_id=product_id,
                platform_name=platform_name,
                platform_code=platform_code,
            )
            for listing, product_id, platform_name, platform_code
            in database_session.execute(statement)
        ]

    @staticmethod
    def list_price_drops(
        database_session: Session,
        *,
        start: datetime,
        end: datetime,
        platform_codes: Sequence[str],
        product_ids: Sequence[int] | None,
    ) -> list[PriceDropRecord]:
        """Return price drops in a window, newest first.

        Both prices must have been in stock: nobody could pay a sold-out
        price, so a lower one is not a saving. ``product_ids`` of None means
        the whole market.
        """

        if product_ids is not None and not product_ids:
            return []

        order = (PriceHistory.captured_at, PriceHistory.id)
        changes = select(
            PriceHistory.id.label("history_id"),
            PriceHistory.listing_id,
            PriceHistory.price,
            PriceHistory.currency,
            PriceHistory.is_available,
            PriceHistory.captured_at,
            func.lag(PriceHistory.price)
            .over(partition_by=PriceHistory.listing_id, order_by=order)
            .label("old_price"),
            func.lag(PriceHistory.currency)
            .over(partition_by=PriceHistory.listing_id, order_by=order)
            .label("old_currency"),
            func.lag(PriceHistory.is_available)
            .over(partition_by=PriceHistory.listing_id, order_by=order)
            .label("was_available"),
        ).where(PriceHistory.captured_at < end)

        if product_ids is not None:
            changes = changes.where(
                PriceHistory.listing_id.in_(
                    select(ProductListing.id)
                    .join(
                        ProductVariant,
                        ProductVariant.id
                        == ProductListing.product_variant_id,
                    )
                    .where(
                        ProductVariant.canonical_product_id.in_(product_ids),
                    )
                )
            )

        change = changes.subquery()
        statement = (
            select(
                change.c.history_id,
                ProductVariant.canonical_product_id,
                Platform.id,
                Platform.name,
                Platform.code,
                Seller.id,
                Seller.name,
                change.c.old_price,
                change.c.price,
                change.c.currency,
                change.c.captured_at,
                and_(
                    ProductListing.is_available.is_(True),
                    ProductListing.current_price == change.c.price,
                ),
            )
            .join(ProductListing, ProductListing.id == change.c.listing_id)
            .join(
                ProductVariant,
                ProductVariant.id == ProductListing.product_variant_id,
            )
            .join(
                CanonicalProduct,
                CanonicalProduct.id == ProductVariant.canonical_product_id,
            )
            .join(Platform, Platform.id == ProductListing.platform_id)
            .outerjoin(Seller, Seller.id == ProductListing.seller_id)
            .where(
                change.c.captured_at >= start,
                change.c.old_price > change.c.price,
                change.c.old_currency == change.c.currency,
                change.c.is_available.is_(True),
                change.c.was_available.is_(True),
                CanonicalProduct.is_active.is_(True),
                ProductVariant.is_active.is_(True),
                Platform.is_active.is_(True),
            )
            .order_by(
                change.c.captured_at.desc(),
                change.c.history_id.desc(),
            )
        )

        if platform_codes:
            statement = statement.where(Platform.code.in_(platform_codes))

        return [
            PriceDropRecord(*row)
            for row in database_session.execute(statement)
        ]

    @staticmethod
    def list_marketplaces(
        database_session: Session,
    ) -> list[MarketplaceOverview]:
        """Return the active marketplaces that have offers, largest first."""

        discount = case(
            (
                ProductListing.original_price > ProductListing.current_price,
                (
                    ProductListing.original_price
                    - ProductListing.current_price
                )
                * 100
                / ProductListing.original_price,
            ),
            else_=0,
        )
        in_stock = ProductListing.is_available.is_(True)
        rows = database_session.execute(
            select(
                Platform,
                func.count(ProductListing.id),
                func.count(ProductListing.id).filter(in_stock),
                func.count(
                    func.distinct(ProductVariant.canonical_product_id),
                ),
                func.count(ProductListing.rating),
                func.avg(discount).filter(in_stock),
                func.max(ProductListing.last_seen_at),
            )
            .join(ProductListing, ProductListing.platform_id == Platform.id)
            .join(
                ProductVariant,
                ProductVariant.id == ProductListing.product_variant_id,
            )
            .where(Platform.is_active.is_(True))
            .group_by(Platform.id)
            .order_by(
                func.count(ProductListing.id).desc(),
                Platform.name.asc(),
            )
        ).all()

        return [MarketplaceOverview(*row) for row in rows]
