"""Read-only queries behind the SME workspace dashboards."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Numeric, and_, case, cast, func, or_, select, tuple_
from sqlalchemy.orm import Session

from app.models.business_product import BusinessProduct
from app.models.canonical_product import CanonicalProduct
from app.models.category import Category
from app.models.competitor_watchlist import CompetitorWatchlist
from app.models.notification_event import (
    EVENT_TYPE_COMPETITOR_RISK,
    NotificationEvent,
)
from app.models.platform import Platform
from app.models.price_history import PriceHistory
from app.models.product_image import ProductImage
from app.models.product_listing import ProductListing
from app.models.product_variant import ProductVariant
from app.models.sales_import import SalesImport
from app.models.sales_record import SalesRecord
from app.models.seller import Seller


@dataclass(frozen=True)
class TrackedProduct:
    """An active SME product with its catalog category."""

    product: BusinessProduct
    category_id: int | None
    category_name: str | None


@dataclass(frozen=True)
class MonitoredListing:
    """An active watchlist entry with the listing it monitors."""

    watchlist: CompetitorWatchlist
    listing: ProductListing
    platform_name: str
    seller_name: str | None


@dataclass(frozen=True)
class NewCatalogListing:
    """A marketplace listing of a product the SME also sells."""

    business_product_id: int
    listing_id: int
    platform_name: str
    first_seen_at: datetime


@dataclass(frozen=True)
class ProductSales:
    """Sales totals of one product in two consecutive windows."""

    business_product_id: int
    revenue: Decimal
    units_sold: int
    previous_revenue: Decimal


@dataclass(frozen=True)
class MarketState:
    """Market-wide averages, and the same averages on unchanged listings."""

    listings_count: int
    average_discount: Decimal | None
    out_of_stock: Decimal | None
    compared_count: int
    compared_discount_now: Decimal | None
    compared_discount_before: Decimal | None
    compared_out_of_stock_now: Decimal | None
    compared_out_of_stock_before: Decimal | None


class SMEDashboardRepository:
    """Read the records the dashboards are calculated from."""

    @staticmethod
    def list_tracked_products(
        database_session: Session,
        *,
        organization_id: int,
    ) -> list[TrackedProduct]:
        """Return active products with the category of their catalog match."""

        rows = database_session.execute(
            select(BusinessProduct, Category.id, Category.name)
            .outerjoin(
                CanonicalProduct,
                CanonicalProduct.id == BusinessProduct.canonical_product_id,
            )
            .outerjoin(
                Category,
                Category.id == CanonicalProduct.category_id,
            )
            .where(
                BusinessProduct.organization_id == organization_id,
                BusinessProduct.is_active.is_(True),
            )
            .order_by(
                BusinessProduct.name.asc(),
                BusinessProduct.id.asc(),
            )
        ).all()

        return [
            TrackedProduct(
                product=product,
                category_id=category_id,
                category_name=category_name,
            )
            for product, category_id, category_name in rows
        ]

    @staticmethod
    def get_primary_images(
        database_session: Session,
        canonical_product_ids: Sequence[int],
    ) -> dict[int, str]:
        """Return the main catalog image of each product."""

        if not canonical_product_ids:
            return {}

        rows = database_session.execute(
            select(
                ProductImage.canonical_product_id,
                ProductImage.image_url,
            )
            .where(
                ProductImage.canonical_product_id.in_(
                    canonical_product_ids,
                ),
            )
            .distinct(ProductImage.canonical_product_id)
            .order_by(
                ProductImage.canonical_product_id,
                ProductImage.is_primary.desc(),
                ProductImage.sort_order.asc(),
                ProductImage.id.asc(),
            )
        ).all()

        return {product_id: image_url for product_id, image_url in rows}

    @staticmethod
    def list_monitored_listings(
        database_session: Session,
        *,
        organization_id: int,
        platform_codes: Sequence[str],
    ) -> list[MonitoredListing]:
        """Return active watchlist entries of active products."""

        statement = (
            select(
                CompetitorWatchlist,
                ProductListing,
                Platform.name,
                Seller.name,
            )
            .join(
                BusinessProduct,
                BusinessProduct.id
                == CompetitorWatchlist.business_product_id,
            )
            .join(
                ProductListing,
                ProductListing.id == CompetitorWatchlist.listing_id,
            )
            .join(Platform, Platform.id == ProductListing.platform_id)
            .outerjoin(Seller, Seller.id == ProductListing.seller_id)
            .where(
                CompetitorWatchlist.organization_id == organization_id,
                CompetitorWatchlist.is_active.is_(True),
                BusinessProduct.is_active.is_(True),
            )
            .order_by(
                ProductListing.current_price.asc(),
                ProductListing.id.asc(),
            )
        )

        if platform_codes:
            statement = statement.where(Platform.code.in_(platform_codes))

        return [
            MonitoredListing(
                watchlist=watchlist,
                listing=listing,
                platform_name=platform_name,
                seller_name=seller_name,
            )
            for watchlist, listing, platform_name, seller_name
            in database_session.execute(statement)
        ]

    @staticmethod
    def get_price_histories(
        database_session: Session,
        *,
        listing_ids: Sequence[int],
        before: datetime,
    ) -> dict[int, list[PriceHistory]]:
        """Return each listing's history, oldest first, up to a moment."""

        histories: dict[int, list[PriceHistory]] = {
            listing_id: [] for listing_id in listing_ids
        }

        if not histories:
            return histories

        statement = (
            select(PriceHistory)
            .where(
                PriceHistory.listing_id.in_(list(histories)),
                PriceHistory.captured_at < before,
            )
            .order_by(
                PriceHistory.listing_id.asc(),
                PriceHistory.captured_at.asc(),
                PriceHistory.id.asc(),
            )
        )

        for point in database_session.scalars(statement):
            histories[point.listing_id].append(point)

        return histories

    @staticmethod
    def list_competitor_risk_events(
        database_session: Session,
        *,
        organization_id: int,
        platform_codes: Sequence[str],
        start: datetime,
        end: datetime,
    ) -> list[NotificationEvent]:
        """Return competitor-risk alerts of one organization, newest first."""

        statement = (
            select(NotificationEvent)
            .where(
                NotificationEvent.event_type == EVENT_TYPE_COMPETITOR_RISK,
                NotificationEvent.payload["organization_id"].astext
                == str(organization_id),
                NotificationEvent.created_at >= start,
                NotificationEvent.created_at < end,
            )
            .order_by(
                NotificationEvent.created_at.desc(),
                NotificationEvent.id.desc(),
            )
        )

        if platform_codes:
            # The event stores the marketplace name, not its code.
            statement = statement.where(
                NotificationEvent.payload["marketplace"].astext.in_(
                    select(Platform.name).where(
                        Platform.code.in_(platform_codes),
                    )
                )
            )

        return list(database_session.scalars(statement))

    @staticmethod
    def list_new_catalog_listings(
        database_session: Session,
        *,
        organization_id: int,
        platform_codes: Sequence[str],
        start: datetime,
        end: datetime,
    ) -> list[NewCatalogListing]:
        """Return listings first seen in the window for products sold."""

        statement = (
            select(
                BusinessProduct.id,
                ProductListing.id,
                Platform.name,
                ProductListing.first_seen_at,
            )
            .join(
                ProductVariant,
                ProductVariant.canonical_product_id
                == BusinessProduct.canonical_product_id,
            )
            .join(
                ProductListing,
                ProductListing.product_variant_id == ProductVariant.id,
            )
            .join(Platform, Platform.id == ProductListing.platform_id)
            .where(
                BusinessProduct.organization_id == organization_id,
                BusinessProduct.is_active.is_(True),
                Platform.is_active.is_(True),
                ProductListing.first_seen_at >= start,
                ProductListing.first_seen_at < end,
            )
            .order_by(
                ProductListing.first_seen_at.desc(),
                ProductListing.id.desc(),
            )
        )

        if platform_codes:
            statement = statement.where(Platform.code.in_(platform_codes))

        return [
            NewCatalogListing(
                business_product_id=product_id,
                listing_id=listing_id,
                platform_name=platform_name,
                first_seen_at=first_seen_at,
            )
            for product_id, listing_id, platform_name, first_seen_at
            in database_session.execute(statement)
        ]

    @staticmethod
    def list_product_sales(
        database_session: Session,
        *,
        organization_id: int,
        previous_start: date,
        start: date,
        end: date,
    ) -> list[ProductSales]:
        """Return sales per active product, highest revenue first."""

        in_period = SalesRecord.sale_date >= start
        revenue = func.coalesce(
            func.sum(SalesRecord.total_revenue).filter(in_period),
            0,
        )
        units = func.coalesce(
            func.sum(SalesRecord.quantity).filter(in_period),
            0,
        )
        previous_revenue = func.coalesce(
            func.sum(SalesRecord.total_revenue).filter(~in_period),
            0,
        )

        rows = database_session.execute(
            select(
                SalesRecord.business_product_id,
                revenue,
                units,
                previous_revenue,
            )
            .join(
                SalesImport,
                SalesImport.id == SalesRecord.sales_import_id,
            )
            .join(
                BusinessProduct,
                BusinessProduct.id == SalesRecord.business_product_id,
            )
            .where(
                SalesImport.organization_id == organization_id,
                BusinessProduct.is_active.is_(True),
                SalesRecord.sale_date >= previous_start,
                SalesRecord.sale_date <= end,
            )
            .group_by(SalesRecord.business_product_id)
            .having(func.sum(SalesRecord.quantity).filter(in_period) > 0)
            .order_by(
                revenue.desc(),
                SalesRecord.business_product_id.asc(),
            )
        ).all()

        return [
            ProductSales(
                business_product_id=product_id,
                revenue=Decimal(product_revenue),
                units_sold=int(product_units),
                previous_revenue=Decimal(product_previous_revenue),
            )
            for (
                product_id,
                product_revenue,
                product_units,
                product_previous_revenue,
            ) in rows
        ]

    @staticmethod
    def list_daily_sales(
        database_session: Session,
        *,
        organization_id: int,
    ) -> dict[int, list[tuple[date, int]]]:
        """Return units sold per product and day, oldest first."""

        rows = database_session.execute(
            select(
                SalesRecord.business_product_id,
                SalesRecord.sale_date,
                func.sum(SalesRecord.quantity),
            )
            .join(
                SalesImport,
                SalesImport.id == SalesRecord.sales_import_id,
            )
            .where(SalesImport.organization_id == organization_id)
            .group_by(
                SalesRecord.business_product_id,
                SalesRecord.sale_date,
            )
            .order_by(
                SalesRecord.business_product_id.asc(),
                SalesRecord.sale_date.asc(),
            )
        ).all()
        sales: dict[int, list[tuple[date, int]]] = {}

        for product_id, sale_date, units in rows:
            sales.setdefault(product_id, []).append((sale_date, int(units)))

        return sales

    @staticmethod
    def get_latest_sale_date(
        database_session: Session,
        *,
        organization_id: int,
    ) -> date | None:
        """Return the newest imported sale date."""

        return database_session.scalar(
            select(func.max(SalesRecord.sale_date))
            .join(
                SalesImport,
                SalesImport.id == SalesRecord.sales_import_id,
            )
            .where(SalesImport.organization_id == organization_id)
        )

    @staticmethod
    def get_market_state(
        database_session: Session,
        *,
        platform_codes: Sequence[str],
        start: datetime,
        end: datetime | None,
    ) -> MarketState:
        """Return market averages at ``end`` and their change since ``start``.

        ``end`` of None means now, read from the listings themselves. The
        comparison uses only listings that already had a state at ``start``,
        so a newly crawled category does not look like a market movement.
        """

        before = _state_at(start, "state_before")

        if end is None:
            now = (
                select(
                    ProductListing.id.label("listing_id"),
                    ProductListing.current_price.label("price"),
                    ProductListing.original_price.label("original_price"),
                    ProductListing.is_available.label("is_available"),
                )
                .subquery("state_now")
            )
        else:
            now = _state_at(end, "state_now")

        discount_now = _discount(now.c.price, now.c.original_price)
        discount_before = _discount(before.c.price, before.c.original_price)
        out_now = case((now.c.is_available.is_(False), 100), else_=0)
        out_before = case((before.c.is_available.is_(False), 100), else_=0)
        compared = before.c.listing_id.is_not(None)
        both_available = and_(
            compared,
            now.c.is_available.is_(True),
            before.c.is_available.is_(True),
        )

        statement = (
            select(
                func.count(now.c.listing_id),
                func.avg(discount_now).filter(now.c.is_available.is_(True)),
                func.avg(out_now),
                func.count(now.c.listing_id).filter(compared),
                func.avg(discount_now).filter(both_available),
                func.avg(discount_before).filter(both_available),
                func.avg(out_now).filter(compared),
                func.avg(out_before).filter(compared),
            )
            .select_from(now)
            .join(ProductListing, ProductListing.id == now.c.listing_id)
            .join(Platform, Platform.id == ProductListing.platform_id)
            .outerjoin(before, before.c.listing_id == now.c.listing_id)
            .where(Platform.is_active.is_(True))
        )

        if platform_codes:
            statement = statement.where(Platform.code.in_(platform_codes))

        return MarketState(*database_session.execute(statement).one())

    @staticmethod
    def count_new_listings(
        database_session: Session,
        *,
        platform_codes: Sequence[str],
        previous_start: datetime,
        start: datetime,
        end: datetime,
    ) -> tuple[int, int, int]:
        """Return new listings now, and a like-for-like pair of counts.

        The first crawl of a marketplace category finds every listing at once.
        A window therefore counts only marketplace and category pairs that had
        already been crawled before that window started.
        """

        first_crawls = (
            select(
                ProductListing.platform_id.label("platform_id"),
                CanonicalProduct.category_id.label("category_id"),
                func.min(ProductListing.first_seen_at).label("first_crawl"),
            )
            .join(
                ProductVariant,
                ProductVariant.id == ProductListing.product_variant_id,
            )
            .join(
                CanonicalProduct,
                CanonicalProduct.id == ProductVariant.canonical_product_id,
            )
            .group_by(
                ProductListing.platform_id,
                CanonicalProduct.category_id,
            )
            .subquery()
        )
        in_period = ProductListing.first_seen_at >= start
        known_before_period = first_crawls.c.first_crawl < start
        known_before_both = first_crawls.c.first_crawl < previous_start

        statement = (
            select(
                func.count().filter(in_period, known_before_period),
                func.count().filter(in_period, known_before_both),
                func.count().filter(~in_period, known_before_both),
            )
            .select_from(ProductListing)
            .join(Platform, Platform.id == ProductListing.platform_id)
            .join(
                ProductVariant,
                ProductVariant.id == ProductListing.product_variant_id,
            )
            .join(
                CanonicalProduct,
                CanonicalProduct.id == ProductVariant.canonical_product_id,
            )
            .join(
                first_crawls,
                tuple_(
                    first_crawls.c.platform_id,
                    first_crawls.c.category_id,
                )
                == tuple_(
                    ProductListing.platform_id,
                    CanonicalProduct.category_id,
                ),
            )
            .where(
                Platform.is_active.is_(True),
                ProductListing.first_seen_at >= previous_start,
                ProductListing.first_seen_at < end,
            )
        )

        if platform_codes:
            statement = statement.where(Platform.code.in_(platform_codes))

        current, comparable, previous = database_session.execute(
            statement,
        ).one()

        return int(current), int(comparable), int(previous)

    @staticmethod
    def list_market_platforms(
        database_session: Session,
        *,
        platform_codes: Sequence[str],
    ) -> list[str]:
        """Return the active marketplaces that have listings, largest first."""

        statement = (
            select(Platform.name)
            .join(ProductListing, ProductListing.platform_id == Platform.id)
            .where(Platform.is_active.is_(True))
            .group_by(Platform.id, Platform.name)
            .order_by(func.count(ProductListing.id).desc(), Platform.name.asc())
        )

        if platform_codes:
            statement = statement.where(Platform.code.in_(platform_codes))

        return list(database_session.scalars(statement))


def _state_at(moment: datetime, name: str):
    """Return each listing's last recorded state before a moment."""

    return (
        select(
            PriceHistory.listing_id,
            PriceHistory.price,
            PriceHistory.original_price,
            PriceHistory.is_available,
        )
        .where(PriceHistory.captured_at < moment)
        .distinct(PriceHistory.listing_id)
        .order_by(
            PriceHistory.listing_id,
            PriceHistory.captured_at.desc(),
            PriceHistory.id.desc(),
        )
        .subquery(name)
    )


def _discount(price, original_price):
    """Return a listing's discount percentage; none is zero, not missing."""

    return case(
        (
            or_(original_price.is_(None), original_price <= price),
            cast(0, Numeric),
        ),
        else_=(original_price - price) * 100 / original_price,
    )
