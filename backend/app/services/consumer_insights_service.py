"""Calculations behind the consumer workspace. Nothing here writes data."""

from bisect import bisect_left
from collections.abc import Iterable, Sequence
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.price_history import PriceHistory
from app.repositories.consumer_insights_repository import (
    AlertTarget,
    CatalogOffer,
    CatalogProduct,
    ConsumerInsightsRepository,
    PriceDropRecord,
)
from app.repositories.sme_dashboard_repository import SMEDashboardRepository
from app.schemas.consumer_insights import (
    ConsumerAlertItem,
    ConsumerAlertsResponse,
    ConsumerDashboardResponse,
    ConsumerMetrics,
    ConsumerProduct,
    CurrentOffer,
    DatedPrice,
    MarketplaceOverviewItem,
    MarketplaceOverviewResponse,
    PriceDropItem,
    PriceDropsResponse,
    ProductPriceTrendResponse,
    TrackedProductItem,
    TrackedProductsResponse,
    TrendPlatform,
    TrendPoint,
)
from app.schemas.sme_dashboard import DailyValue, DashboardMetric
from app.services.reporting_window import (
    ReportingWindow,
    build_reporting_window,
    day_start,
    percentage_change,
    state_before,
)


CENT = Decimal("0.01")
TENTH = Decimal("0.1")
DEFAULT_CURRENCY = "PKR"


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


class _Prices:
    """Offers of some products with their price history."""

    def __init__(
        self,
        offers: Sequence[CatalogOffer],
        histories: dict[int, list[PriceHistory]],
        now: datetime,
    ) -> None:
        self.histories = histories
        self.now = now
        self._by_product: dict[int, list[CatalogOffer]] = {}

        for offer in offers:
            self._by_product.setdefault(offer.product_id, []).append(offer)

    def currency(self, product_id: int) -> str:
        """Return the currency a product is compared in."""

        offers = self._by_product.get(product_id, [])
        currencies = {offer.listing.currency for offer in offers}

        if not currencies or DEFAULT_CURRENCY in currencies:
            return DEFAULT_CURRENCY

        return offers[0].listing.currency

    def offers(self, product_id: int) -> list[CatalogOffer]:
        """Return the product's offers in its currency."""

        currency = self.currency(product_id)

        return [
            offer
            for offer in self._by_product.get(product_id, [])
            if offer.listing.currency == currency
        ]

    def price_at(
        self,
        offer: CatalogOffer,
        moment: datetime,
    ) -> Decimal | None:
        """Return the price at a moment, or None when out of stock."""

        listing = offer.listing

        if moment >= self.now:
            return listing.current_price if listing.is_available else None

        point = state_before(self.histories[listing.id], moment)

        if (
            point is None
            or not point.is_available
            or point.currency != listing.currency
        ):
            return None

        return point.price

    def lowest_at(
        self,
        product_id: int,
        moment: datetime,
    ) -> tuple[Decimal, CatalogOffer] | None:
        """Return the cheapest in-stock offer at a moment."""

        priced = [
            (price, offer)
            for offer in self.offers(product_id)
            if (price := self.price_at(offer, moment)) is not None
        ]

        return min(priced, key=lambda item: item[0]) if priced else None


def _group_drops(
    records: Iterable[PriceDropRecord],
) -> list[list[PriceDropRecord]]:
    """Group the same drop recorded on several offers of one seller."""

    groups: dict[tuple, list[PriceDropRecord]] = {}

    for record in records:
        key = (
            record.product_id,
            record.platform_id,
            record.seller_id,
            record.old_price,
            record.new_price,
            record.captured_at.astimezone(settings.digest_zoneinfo).date(),
        )
        groups.setdefault(key, []).append(record)

    return list(groups.values())


class ConsumerInsightsService:
    """Build the consumer screens from saved products and stored prices."""

    def __init__(
        self,
        repository: ConsumerInsightsRepository | None = None,
        history_repository: SMEDashboardRepository | None = None,
    ) -> None:
        self.repository = repository or ConsumerInsightsRepository()
        # Images and price histories are read the same way for both roles.
        self.history_repository = (
            history_repository or SMEDashboardRepository()
        )

    def _load_products(
        self,
        database_session: Session,
        product_ids: Sequence[int],
    ) -> dict[int, ConsumerProduct]:
        products: dict[int, CatalogProduct] = self.repository.get_products(
            database_session,
            product_ids,
        )
        images = self.history_repository.get_primary_images(
            database_session,
            list(products),
        )

        return {
            product_id: ConsumerProduct(
                id=product_id,
                name=item.product.name,
                image_url=images.get(product_id),
                category_name=item.category_name,
                category_slug=item.category_slug,
                brand_name=item.brand_name,
            )
            for product_id, item in products.items()
        }

    def _load_prices(
        self,
        database_session: Session,
        *,
        product_ids: Sequence[int],
        platform_codes: Sequence[str],
        now: datetime,
    ) -> _Prices:
        offers = self.repository.list_offers(
            database_session,
            product_ids=product_ids,
            platform_codes=platform_codes,
        )

        return _Prices(
            offers,
            self.history_repository.get_price_histories(
                database_session,
                listing_ids=[offer.listing.id for offer in offers],
                before=now,
            ),
            now,
        )

    def _load_tracking(
        self,
        database_session: Session,
        *,
        user_id: int,
    ) -> tuple[dict[int, datetime], set[int], list[AlertTarget]]:
        """Return when each product was first tracked, saves and alerts.

        A product is tracked when it is saved or has an active alert.
        """

        saved = self.repository.list_watchlist_items(
            database_session,
            user_id=user_id,
        )
        targets = self.repository.list_alert_targets(
            database_session,
            user_id=user_id,
        )
        tracked_since: dict[int, datetime] = {}

        for product_id, created_at in (
            *(
                (item.canonical_product_id, item.created_at)
                for item in saved
            ),
            *(
                (target.product_id, target.alert.created_at)
                for target in targets
                if target.alert.is_active and target.product_id is not None
            ),
        ):
            first = tracked_since.get(product_id)

            if first is None or created_at < first:
                tracked_since[product_id] = created_at

        active_ids = self.repository.get_products(
            database_session,
            list(tracked_since),
        )

        return (
            {
                product_id: since
                for product_id, since in tracked_since.items()
                if product_id in active_ids
            },
            {item.canonical_product_id for item in saved},
            targets,
        )

    # -- Dashboard --------------------------------------------------------

    def get_dashboard(
        self,
        database_session: Session,
        *,
        user_id: int,
        start_date: date | None,
        end_date: date | None,
        platform_codes: Sequence[str],
    ) -> ConsumerDashboardResponse:
        """Return the figures at the top of the consumer dashboard."""

        window = build_reporting_window(start_date, end_date)
        tracked_since, _saved, targets = self._load_tracking(
            database_session,
            user_id=user_id,
        )
        drops = _group_drops(
            self.repository.list_price_drops(
                database_session,
                start=window.previous_start,
                end=window.end,
                platform_codes=platform_codes,
                product_ids=list(tracked_since),
            )
        )
        alerts = [target.alert for target in targets]

        return ConsumerDashboardResponse(
            period=window.period,
            metrics=ConsumerMetrics(
                tracked_products=self._growth_metric(
                    tracked_since.values(),
                    window,
                    "Products that are in your watchlist or have an active "
                    "alert now, counted from the day you added each one.",
                ),
                active_alerts=self._growth_metric(
                    (
                        alert.created_at
                        for alert in alerts
                        if alert.is_active and not alert.is_triggered
                    ),
                    window,
                    "Alerts still waiting for their target price, counted "
                    "from the day you created each one.",
                ),
                price_drops=self._drop_metric(drops, window),
            ),
            triggered_alerts=sum(alert.is_triggered for alert in alerts),
            paused_alerts=sum(not alert.is_active for alert in alerts),
            notifications_sent=sum(
                alert.notification_count for alert in alerts
            ),
        )

    @staticmethod
    def _growth_metric(
        moments: Iterable[datetime],
        window: ReportingWindow,
        note: str,
    ) -> DashboardMetric:
        created = sorted(moments)
        value = bisect_left(created, window.end)
        previous = bisect_left(created, window.start)

        return DashboardMetric(
            value=value,
            previous_value=previous,
            change_percentage=percentage_change(value, previous),
            trend=[
                DailyValue(
                    day=day,
                    value=Decimal(bisect_left(created, day_end)),
                )
                for day, day_end in window.days()
            ],
            note=note,
        )

    @staticmethod
    def _drop_metric(
        drops: Sequence[Sequence[PriceDropRecord]],
        window: ReportingWindow,
    ) -> DashboardMetric:
        times = sorted(group[0].captured_at for group in drops)
        previous = bisect_left(times, window.start)
        value = len(times) - previous

        return DashboardMetric(
            value=value,
            previous_value=previous,
            change_percentage=percentage_change(value, previous),
            trend=[
                DailyValue(
                    day=day,
                    value=Decimal(
                        bisect_left(times, day_end)
                        - bisect_left(times, day_start(day))
                    ),
                )
                for day, day_end in window.days()
            ],
            note=(
                "In-stock price drops recorded on your tracked products in "
                "the selected dates. The same drop on several offers of one "
                "seller counts once."
            ),
        )

    def list_price_drops(
        self,
        database_session: Session,
        *,
        user_id: int,
        scope: Literal["tracked", "market"],
        start_date: date | None,
        end_date: date | None,
        platform_codes: Sequence[str],
        limit: int,
        offset: int,
    ) -> PriceDropsResponse:
        """Return recorded price drops, newest first."""

        window = build_reporting_window(start_date, end_date)
        product_ids: list[int] | None = None

        if scope == "tracked":
            tracked_since, _saved, _targets = self._load_tracking(
                database_session,
                user_id=user_id,
            )
            product_ids = list(tracked_since)

        groups = _group_drops(
            self.repository.list_price_drops(
                database_session,
                start=window.start,
                end=window.end,
                platform_codes=platform_codes,
                product_ids=product_ids,
            )
        )
        page = groups[offset:offset + limit]
        products = self._load_products(
            database_session,
            list({group[0].product_id for group in page}),
        )

        return PriceDropsResponse(
            scope=scope,
            period=window.period,
            total=len(groups),
            items=[
                self._build_drop(group, products[group[0].product_id])
                for group in page
                if group[0].product_id in products
            ],
        )

    @staticmethod
    def _build_drop(
        group: Sequence[PriceDropRecord],
        product: ConsumerProduct,
    ) -> PriceDropItem:
        drop = group[0]

        return PriceDropItem(
            id=drop.history_id,
            product=product,
            platform=drop.platform_name,
            platform_code=drop.platform_code,
            seller=drop.seller_name,
            old_price=drop.old_price,
            new_price=drop.new_price,
            drop_percentage=-percentage_change(
                drop.new_price,
                drop.old_price,
            ),
            currency=drop.currency,
            offers=len(group),
            is_current=any(record.is_current for record in group),
            occurred_at=drop.captured_at,
        )

    # -- Tracked products and alerts --------------------------------------

    def list_tracked_products(
        self,
        database_session: Session,
        *,
        user_id: int,
        platform_codes: Sequence[str],
    ) -> TrackedProductsResponse:
        """Return saved and alerted products with today's lowest price."""

        window = build_reporting_window(None, None)
        tracked_since, saved, targets = self._load_tracking(
            database_session,
            user_id=user_id,
        )
        product_ids = list(tracked_since)
        products = self._load_products(database_session, product_ids)
        prices = self._load_prices(
            database_session,
            product_ids=product_ids,
            platform_codes=platform_codes,
            now=window.now,
        )
        items: list[TrackedProductItem] = []

        for product_id, since in sorted(
            tracked_since.items(),
            key=lambda item: item[1],
            reverse=True,
        ):
            offers = prices.offers(product_id)
            current = prices.lowest_at(product_id, window.now)
            earlier = prices.lowest_at(product_id, window.start)
            trend = [
                (day, prices.lowest_at(product_id, day_end))
                for day, day_end in window.days()
            ]
            items.append(
                TrackedProductItem(
                    product=products[product_id],
                    lowest_price=current[0] if current else None,
                    currency=prices.currency(product_id),
                    platform=current[1].platform_name if current else None,
                    platform_code=(
                        current[1].platform_code if current else None
                    ),
                    change_percentage=(
                        percentage_change(current[0], earlier[0])
                        if current and earlier
                        else None
                    ),
                    available_offers=sum(
                        offer.listing.is_available for offer in offers
                    ),
                    trend=[
                        DailyValue(day=day, value=lowest and lowest[0])
                        for day, lowest in trend
                    ],
                    is_watchlisted=product_id in saved,
                    active_alerts=sum(
                        target.product_id == product_id
                        and target.alert.is_active
                        for target in targets
                    ),
                    tracked_since=since,
                    last_checked_at=max(
                        (offer.listing.last_seen_at for offer in offers),
                        default=None,
                    ),
                )
            )

        return TrackedProductsResponse(
            period=window.period,
            total=len(items),
            items=items,
        )

    def list_alerts(
        self,
        database_session: Session,
        *,
        user_id: int,
    ) -> ConsumerAlertsResponse:
        """Return alerts with the price each one is compared with."""

        now = build_reporting_window(None, None).now
        targets = self.repository.list_alert_targets(
            database_session,
            user_id=user_id,
        )
        product_ids = list(
            {
                target.product_id
                for target in targets
                if target.product_id is not None
            }
        )
        products = self._load_products(database_session, product_ids)
        offers = self.repository.list_offers(
            database_session,
            product_ids=product_ids,
            platform_codes=[],
        )

        return ConsumerAlertsResponse(
            total=len(targets),
            items=[
                self._build_alert(target, products, offers)
                for target in targets
            ],
        )

    @staticmethod
    def _build_alert(
        target: AlertTarget,
        products: dict[int, ConsumerProduct],
        offers: Sequence[CatalogOffer],
    ) -> ConsumerAlertItem:
        alert = target.alert
        # Offers are sorted by price, so the first match is the cheapest.
        current = next(
            (
                offer
                for offer in offers
                if offer.listing.is_available
                and offer.listing.currency == alert.currency
                and (
                    offer.listing.id == alert.listing_id
                    if alert.listing_id is not None
                    else offer.product_id == alert.canonical_product_id
                )
            ),
            None,
        )

        return ConsumerAlertItem(
            id=alert.id,
            target_type=(
                "product" if alert.listing_id is None else "listing"
            ),
            product=products.get(target.product_id),
            listing_title=target.listing.title if target.listing else None,
            target_price=alert.target_price,
            currency=alert.currency,
            current_price=current.listing.current_price if current else None,
            platform=current.platform_name if current else None,
            platform_code=current.platform_code if current else None,
            gap_percentage=(
                percentage_change(
                    current.listing.current_price,
                    alert.target_price,
                )
                if current
                else None
            ),
            is_active=alert.is_active,
            is_triggered=alert.is_triggered,
            notification_count=alert.notification_count,
            created_at=alert.created_at,
            triggered_at=alert.triggered_at,
            last_checked_at=alert.last_checked_at,
        )

    # -- Public price trend and marketplaces ------------------------------

    def get_price_trend(
        self,
        database_session: Session,
        *,
        product_id: int,
        start_date: date | None,
        end_date: date | None,
        platform_codes: Sequence[str],
    ) -> ProductPriceTrendResponse:
        """Return the lowest in-stock price of each day and marketplace."""

        window = build_reporting_window(start_date, end_date)
        product = self._load_products(database_session, [product_id]).get(
            product_id,
        )

        if product is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product not found",
            )

        prices = self._load_prices(
            database_session,
            product_ids=[product_id],
            platform_codes=platform_codes,
            now=window.now,
        )
        offers = prices.offers(product_id)
        platforms = {
            offer.platform_code: offer.platform_name for offer in offers
        }
        points: list[TrendPoint] = []

        for day, day_end in window.days():
            by_platform: dict[str, Decimal | None] = dict.fromkeys(platforms)

            for offer in offers:
                price = prices.price_at(offer, day_end)
                lowest = by_platform[offer.platform_code]

                if price is not None and (lowest is None or price < lowest):
                    by_platform[offer.platform_code] = price

            known = [
                price for price in by_platform.values() if price is not None
            ]
            points.append(
                TrendPoint(
                    day=day,
                    lowest=min(known) if known else None,
                    prices=by_platform,
                )
            )

        daily = [
            DatedPrice(price=point.lowest, day=point.day)
            for point in points
            if point.lowest is not None
        ]
        current = prices.lowest_at(product_id, window.now)
        week_ago = prices.lowest_at(
            product_id,
            window.now - timedelta(days=7),
        )
        first_points = [
            history[0].captured_at
            for offer in offers
            if (history := prices.histories[offer.listing.id])
        ]

        return ProductPriceTrendResponse(
            period=window.period,
            product=product,
            currency=prices.currency(product_id),
            current=(
                CurrentOffer(
                    price=current[0],
                    platform=current[1].platform_name,
                    platform_code=current[1].platform_code,
                )
                if current
                else None
            ),
            week_change_percentage=(
                percentage_change(current[0], week_ago[0])
                if current and week_ago
                else None
            ),
            history_start=(
                min(first_points)
                .astimezone(settings.digest_zoneinfo)
                .date()
                if first_points
                else None
            ),
            platforms=[
                TrendPlatform(code=code, name=name)
                for code, name in sorted(
                    platforms.items(),
                    key=lambda item: item[1],
                )
            ],
            points=points,
            average_price=(
                _money(
                    sum((item.price for item in daily), Decimal("0"))
                    / len(daily)
                )
                if daily
                else None
            ),
            # The most recent day, when a price was reached more than once.
            lowest=(
                min(reversed(daily), key=lambda item: item.price)
                if daily
                else None
            ),
            highest=(
                max(reversed(daily), key=lambda item: item.price)
                if daily
                else None
            ),
            change_amount=(
                daily[-1].price - daily[0].price if daily else None
            ),
            change_percentage=(
                percentage_change(daily[-1].price, daily[0].price)
                if daily
                else None
            ),
        )

    def list_marketplaces(
        self,
        database_session: Session,
    ) -> MarketplaceOverviewResponse:
        """Return what VEXTRO tracks on each marketplace."""

        rows = self.repository.list_marketplaces(database_session)

        return MarketplaceOverviewResponse(
            total_listings=sum(row.listings for row in rows),
            items=[
                MarketplaceOverviewItem(
                    code=row.platform.code,
                    name=row.platform.name,
                    base_url=row.platform.base_url,
                    listings=row.listings,
                    available_listings=row.available_listings,
                    products=row.products,
                    rated_listings=row.rated_listings,
                    average_discount_percentage=(
                        Decimal(row.average_discount).quantize(
                            TENTH,
                            rounding=ROUND_HALF_UP,
                        )
                        if row.average_discount is not None
                        else None
                    ),
                    last_checked_at=row.last_checked_at,
                )
                for row in rows
            ],
        )
