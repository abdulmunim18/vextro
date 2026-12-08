"""Calculations behind the SME workspace dashboards.

Nothing here writes to the database. Competitor figures come from the SME's
own active watchlist. VEXTRO keeps no history of stock levels or of the SME's
own prices, so no change or trend is reported for either.
"""

from bisect import bisect_left
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from math import ceil

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.price_history import PriceHistory
from app.repositories.sme_dashboard_repository import (
    MonitoredListing,
    SMEDashboardRepository,
    TrackedProduct,
)
from app.repositories.sme_repository import SMERepository
from app.schemas.sme_dashboard import (
    AlertType,
    CategoryOption,
    CompetitorMovementItem,
    CompetitorMovementsResponse,
    CompetitorOffer,
    DailyValue,
    DashboardMetric,
    DashboardMetrics,
    DemandForecastResponse,
    ForecastPoint,
    MarketMetric,
    MarketSnapshot,
    PriceMovementPoint,
    PriceMovementResponse,
    PriceMovementSeries,
    PricingGapItem,
    PricingItem,
    PricingOverviewResponse,
    PricingRecommendation,
    ProductReference,
    RecommendationSummary,
    ReorderItem,
    ReorderResponse,
    ScoreLabel,
    SmeAlertItem,
    SmeAlertListResponse,
    SmeDashboardResponse,
    SmeSearchCompetitor,
    SmeSearchProduct,
    SmeSearchResponse,
    TopProductItem,
    TopProductsResponse,
)
from app.services.pricing_advisor_service import (
    MINIMUM_SAFE_MARGIN_PERCENTAGE,
)
from app.services.reporting_window import (
    ReportingWindow,
    build_reporting_window,
    day_start,
    percentage_change,
    price_changes,
    state_before,
)
from app.services.smart_inventory_service import advise_inventory


FORECAST_HORIZONS = [7, 14, 30]
RECENT_ALERT_COUNT = 3
DASHBOARD_PRODUCT_COUNT = 5
CHART_COMPETITOR_COUNT = 3
SEARCH_RESULT_COUNT = 6

# Pricing score weights and cut-offs. They are rules of thumb, not a trained
# model, so SCORE_NOTE states them to the user.
SCORE_WEIGHT_ABOVE_AVERAGE = Decimal("6")
SCORE_WEIGHT_ABOVE_LOWEST = Decimal("2")
GOOD_SCORE = 75
BELOW_AVERAGE_SCORE = 60
SCORE_NOTE = (
    "Score = 100, minus 6 points for each 1% above the market average, "
    "minus 2 points for each 1% above the lowest competitor (minimum 0). "
    "Good is 75 or more, Below Avg. is 60 to 74, Poor is under 60."
)
ABOVE_AVERAGE_TOLERANCE = Decimal("1")
BELOW_LOWEST_TOLERANCE = Decimal("3")

HUNDRED = Decimal("100")
CENT = Decimal("0.01")
TENTH = Decimal("0.1")

FORECAST_METHOD_NAMES = {
    "last_week": "last week's sales",
    "moving_average": "28-day average",
    "historical_mean": "all-time average",
    "weekday_mean": "weekday averages",
    "exponential_smoothing": "exponential smoothing",
    "combined": "combined averages",
    "croston": "Croston (slow movers)",
    "calendar": "Ramadan/Eid calendar",
    "holt_winters": "Holt-Winters",
    "sarima": "SARIMA",
}


@dataclass(frozen=True)
class PricingEvaluation:
    """Position of one price among its available competitors."""

    market_average: Decimal | None
    lowest: Decimal | None
    gap: Decimal | None
    gap_percentage: Decimal | None
    score: int | None
    recommendation: PricingRecommendation
    reason: str
    suggested_min: Decimal | None = None
    suggested_max: Decimal | None = None


def _quantize(value: Decimal, places: Decimal = CENT) -> Decimal:
    return value.quantize(places, rounding=ROUND_HALF_UP)


def _optional(value: Decimal | float | None, places: Decimal = TENTH):
    return None if value is None else _quantize(Decimal(str(value)), places)


def _mean(values: Sequence[Decimal]) -> Decimal:
    return sum(values, Decimal("0")) / Decimal(len(values))


def _forecast_method_note(methods: dict[str, int]) -> str:
    """Say which methods the included products' forecasts used."""

    used = ", ".join(
        f"{FORECAST_METHOD_NAMES.get(name, name)} ({count})"
        for name, count in sorted(methods.items(), key=lambda entry: -entry[1])
    )
    left_out = "Weather" if "calendar" in methods else "Holidays, weather"
    return (
        "Each product is forecast from its own past sales"
        + (f" using {used}." if used else ".")
        + f" {left_out} and market prices are not included."
    )


def score_label(score: int | None) -> ScoreLabel | None:
    """Return the label shown next to a competitiveness score."""

    if score is None:
        return None

    if score >= GOOD_SCORE:
        return "good"

    return "below_average" if score >= BELOW_AVERAGE_SCORE else "poor"


def calculate_score(
    own_price: Decimal,
    competitor_prices: Sequence[Decimal],
) -> int:
    """Score a price from 0 to 100 as described by SCORE_NOTE."""

    average = _mean(competitor_prices)
    lowest = min(competitor_prices)
    above_average = max(
        Decimal("0"),
        (own_price - average) / average * HUNDRED,
    )
    above_lowest = max(
        Decimal("0"),
        (own_price - lowest) / lowest * HUNDRED,
    )
    score = (
        HUNDRED
        - above_average * SCORE_WEIGHT_ABOVE_AVERAGE
        - above_lowest * SCORE_WEIGHT_ABOVE_LOWEST
    )

    return int(_quantize(max(Decimal("0"), score), Decimal("1")))


def evaluate_pricing(
    *,
    own_price: Decimal | None,
    cost_price: Decimal | None,
    competitors: Sequence[tuple[Decimal, Decimal]],
) -> PricingEvaluation:
    """Recommend one action from available (price, alert threshold) pairs.

    "At risk" is kept for positions a price change alone does not fix, so
    every product has exactly one recommendation.
    """

    prices = [price for price, _threshold in competitors]
    average = _quantize(_mean(prices)) if prices else None
    lowest = min(prices) if prices else None

    if not own_price or average is None or lowest is None:
        return PricingEvaluation(
            market_average=average,
            lowest=lowest,
            gap=None,
            gap_percentage=None,
            score=None,
            recommendation="no_data",
            reason=(
                "Add a selling price to compare this product."
                if not own_price
                else "No monitored competitor is in stock right now."
            ),
        )

    gap = own_price - average
    gap_percentage = gap / average * HUNDRED
    margin_share = (HUNDRED - MINIMUM_SAFE_MARGIN_PERCENTAGE) / HUNDRED
    # The lowest price that still keeps the minimum margin, rounded up.
    floor = (
        (cost_price / margin_share).quantize(CENT, rounding=ROUND_CEILING)
        if cost_price is not None
        else None
    )
    is_undercut = any(
        (own_price - price) / price * HUNDRED >= threshold
        for price, threshold in competitors
    )

    recommendation: PricingRecommendation = "hold"
    reason = "Your price is in line with the monitored market."
    suggested_min: Decimal | None = None
    suggested_max: Decimal | None = None

    if floor is not None and own_price < floor:
        if floor <= average:
            recommendation = "increase"
            reason = (
                "Your margin is below 10%, and the market average leaves "
                "room to raise the price."
            )
            suggested_min, suggested_max = floor, average
        else:
            recommendation = "at_risk"
            reason = (
                "Your margin is below 10%, and a price that restores it "
                "would be above the market average. Review your cost."
            )
    elif gap_percentage >= ABOVE_AVERAGE_TOLERANCE:
        if floor is not None and floor > average:
            recommendation = "at_risk"
            reason = (
                "You are above the market average, but matching it would "
                "leave a margin below 10%. Review your cost."
            )
        else:
            recommendation = "decrease"
            reason = (
                "You are above the market average. The suggested range runs "
                "from the lowest competitor to the average"
                + (
                    " and keeps a 10% margin."
                    if floor is not None
                    else ". Add a cost price to check the margin."
                )
            )
            suggested_min = max(lowest, floor or lowest)
            suggested_max = average
    elif is_undercut:
        recommendation = "at_risk"
        reason = (
            "Your price is near the market average, but a competitor is "
            "cheaper by at least your alert threshold."
        )
    elif (lowest - own_price) / lowest * HUNDRED >= BELOW_LOWEST_TOLERANCE:
        recommendation = "increase"
        reason = (
            "You are at least 3% below the lowest competitor, so there is "
            "room to raise the price up to theirs."
        )
        suggested_min = suggested_max = lowest

    return PricingEvaluation(
        market_average=average,
        lowest=lowest,
        gap=_quantize(gap),
        gap_percentage=_quantize(gap_percentage, TENTH),
        score=calculate_score(own_price, prices),
        recommendation=recommendation,
        reason=reason,
        suggested_min=suggested_min,
        suggested_max=suggested_max,
    )


def _competitor_name(offer: MonitoredListing) -> str:
    return offer.seller_name or offer.platform_name


class _Workspace:
    """Products and monitored listings of one organization."""

    def __init__(
        self,
        products: list[TrackedProduct],
        images: dict[int, str],
        offers: list[MonitoredListing],
        histories: dict[int, list[PriceHistory]],
        now: datetime,
    ) -> None:
        self.products = products
        self.offers = offers
        self.histories = histories
        self.now = now
        self._images = images
        self._products_by_id = {
            item.product.id: item for item in products
        }
        self.offers_by_product: dict[int, list[MonitoredListing]] = {}

        for offer in offers:
            self.offers_by_product.setdefault(
                offer.watchlist.business_product_id,
                [],
            ).append(offer)

    @property
    def unique_offers(self) -> list[MonitoredListing]:
        """Return each listing once, even if several products watch it."""

        return list(
            {offer.listing.id: offer for offer in self.offers}.values()
        )

    def find(self, product_id: int) -> TrackedProduct | None:
        return self._products_by_id.get(product_id)

    def reference(self, item: TrackedProduct) -> ProductReference:
        product = item.product

        return ProductReference(
            business_product_id=product.id,
            name=product.name,
            sku=product.sku,
            category_id=item.category_id,
            category_name=item.category_name,
            image_url=self._images.get(product.canonical_product_id),
            currency=product.currency,
        )

    def comparable_offers(
        self,
        item: TrackedProduct,
    ) -> list[MonitoredListing]:
        """Return the product's offers in the currency it is sold in."""

        return [
            offer
            for offer in self.offers_by_product.get(item.product.id, [])
            if offer.listing.currency == item.product.currency
        ]

    def price_at(
        self,
        offer: MonitoredListing,
        moment: datetime,
    ) -> Decimal | None:
        """Return the price at a moment, or None when out of stock."""

        listing = offer.listing

        if moment > self.now:
            return listing.current_price if listing.is_available else None

        point = state_before(self.histories[listing.id], moment)

        if (
            point is None
            or not point.is_available
            or point.currency != listing.currency
        ):
            return None

        return point.price

    def available_prices(
        self,
        item: TrackedProduct,
        moment: datetime,
    ) -> list[Decimal]:
        prices = (
            self.price_at(offer, moment)
            for offer in self.comparable_offers(item)
        )

        return [price for price in prices if price is not None]


class SMEDashboardService:
    """Build the SME dashboards for an organization the user can access."""

    def __init__(
        self,
        repository: SMEDashboardRepository | None = None,
        sme_repository: SMERepository | None = None,
    ) -> None:
        self.repository = repository or SMEDashboardRepository()
        self.sme_repository = sme_repository or SMERepository()

    def _require_access(
        self,
        database_session: Session,
        *,
        organization_id: int,
        user_id: int,
    ) -> None:
        organization = self.sme_repository.get_organization_for_user(
            database_session,
            organization_id=organization_id,
            user_id=user_id,
        )

        if organization is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="The requested organization was not found.",
            )

    def _load_workspace(
        self,
        database_session: Session,
        *,
        organization_id: int,
        platform_codes: Sequence[str],
        window: ReportingWindow,
        with_history: bool = True,
    ) -> _Workspace:
        products = self.repository.list_tracked_products(
            database_session,
            organization_id=organization_id,
        )
        images = self.repository.get_primary_images(
            database_session,
            [
                item.product.canonical_product_id
                for item in products
                if item.product.canonical_product_id is not None
            ],
        )
        offers = self.repository.list_monitored_listings(
            database_session,
            organization_id=organization_id,
            platform_codes=platform_codes,
        )
        histories = (
            self.repository.get_price_histories(
                database_session,
                listing_ids=[offer.listing.id for offer in offers],
                before=window.end,
            )
            if with_history
            else {}
        )

        return _Workspace(products, images, offers, histories, window.now)

    # -- Overview ---------------------------------------------------------

    def get_dashboard(
        self,
        database_session: Session,
        *,
        organization_id: int,
        user_id: int,
        start_date: date | None,
        end_date: date | None,
        platform_codes: Sequence[str],
    ) -> SmeDashboardResponse:
        """Return everything on the Overview page except the forecasts."""

        self._require_access(
            database_session,
            organization_id=organization_id,
            user_id=user_id,
        )
        window = build_reporting_window(start_date, end_date)
        workspace = self._load_workspace(
            database_session,
            organization_id=organization_id,
            platform_codes=platform_codes,
            window=window,
        )
        risk_events = self.repository.list_competitor_risk_events(
            database_session,
            organization_id=organization_id,
            platform_codes=platform_codes,
            start=window.previous_start,
            end=window.end,
        )
        alerts = self._build_alerts(
            database_session,
            organization_id=organization_id,
            platform_codes=platform_codes,
            window=window,
            workspace=workspace,
            risk_events=risk_events,
        )
        gaps = self._build_pricing_gaps(workspace, window)

        return SmeDashboardResponse(
            period=window.period,
            metrics=self._build_metrics(workspace, window, risk_events),
            pricing_gap_total=len(gaps),
            pricing_gaps=gaps[:DASHBOARD_PRODUCT_COUNT],
            recent_alerts=alerts[:RECENT_ALERT_COUNT],
            top_products=self._build_top_products(
                database_session,
                organization_id=organization_id,
                window=window,
                workspace=workspace,
            )[:RECENT_ALERT_COUNT],
            latest_sale_date=self.repository.get_latest_sale_date(
                database_session,
                organization_id=organization_id,
            ),
            market_snapshot=self._build_market_snapshot(
                database_session,
                platform_codes=platform_codes,
                window=window,
            ),
        )

    @staticmethod
    def _build_metrics(
        workspace: _Workspace,
        window: ReportingWindow,
        risk_events: Sequence,
    ) -> DashboardMetrics:
        def growth(moments: Iterable[datetime], note: str) -> DashboardMetric:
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

        event_times = sorted(event.created_at for event in risk_events)
        period_start = bisect_left(event_times, window.start)
        period_alerts = len(event_times) - period_start

        return DashboardMetrics(
            tracked_skus=growth(
                (item.product.created_at for item in workspace.products),
                "Products that are active now, counted from the day each "
                "one was added.",
            ),
            competitor_listings=growth(
                (offer.watchlist.created_at for offer in workspace.offers),
                "Competitor listings you monitor now, counted from the day "
                "each one was added.",
            ),
            low_stock_items=DashboardMetric(
                value=sum(
                    item.product.stock_level <= item.product.reorder_level
                    for item in workspace.products
                ),
                previous_value=None,
                change_percentage=None,
                trend=[],
                note=(
                    "Products at or below their reorder level right now. "
                    "VEXTRO does not keep stock history, so there is no "
                    "change or trend."
                ),
            ),
            pricing_alerts=DashboardMetric(
                value=period_alerts,
                previous_value=period_start,
                change_percentage=percentage_change(period_alerts, period_start),
                trend=[
                    DailyValue(
                        day=day,
                        value=Decimal(
                            bisect_left(event_times, day_end)
                            - bisect_left(event_times, day_start(day))
                        ),
                    )
                    for day, day_end in window.days()
                ],
                note=(
                    "Competitor price-risk alerts sent in the selected "
                    "dates."
                ),
            ),
        )

    @staticmethod
    def _build_pricing_gaps(
        workspace: _Workspace,
        window: ReportingWindow,
    ) -> list[PricingGapItem]:
        """Compare current prices, largest gap first."""

        items: list[PricingGapItem] = []

        for item in workspace.products:
            own_price = item.product.selling_price
            available = [
                offer
                for offer in workspace.comparable_offers(item)
                if offer.listing.is_available
            ]

            if not own_price or not available:
                continue

            lowest = min(
                available,
                key=lambda offer: offer.listing.current_price,
            )
            lowest_price = lowest.listing.current_price
            trend = []

            for day, day_end in window.days():
                prices = workspace.available_prices(item, day_end)
                trend.append(
                    DailyValue(
                        day=day,
                        value=min(prices) if prices else None,
                    )
                )

            items.append(
                PricingGapItem(
                    product=workspace.reference(item),
                    own_price=own_price,
                    lowest_competitor_price=lowest_price,
                    lowest_competitor_platform=lowest.platform_name,
                    lowest_competitor_seller=lowest.seller_name,
                    price_gap_percentage=_quantize(
                        (own_price - lowest_price) / lowest_price * HUNDRED,
                        TENTH,
                    ),
                    trend=trend,
                )
            )

        return sorted(
            items,
            key=lambda gap: gap.price_gap_percentage,
            reverse=True,
        )

    def _build_market_snapshot(
        self,
        database_session: Session,
        *,
        platform_codes: Sequence[str],
        window: ReportingWindow,
    ) -> MarketSnapshot:
        state = self.repository.get_market_state(
            database_session,
            platform_codes=platform_codes,
            start=window.start,
            end=None if window.period.is_current else window.end,
        )
        new_listings, comparable, previous = (
            self.repository.count_new_listings(
                database_session,
                platform_codes=platform_codes,
                previous_start=window.previous_start,
                start=window.start,
                end=window.end,
            )
        )

        def metric(value, now, before) -> MarketMetric:
            return MarketMetric(
                value=_optional(value),
                change=(
                    None
                    if now is None or before is None
                    else _optional(now - before)
                ),
            )

        return MarketSnapshot(
            average_discount_percentage=metric(
                state.average_discount,
                state.compared_discount_now,
                state.compared_discount_before,
            ),
            out_of_stock_percentage=metric(
                state.out_of_stock,
                state.compared_out_of_stock_now,
                state.compared_out_of_stock_before,
            ),
            new_listings=new_listings,
            new_listings_change_percentage=percentage_change(comparable, previous),
            listings_count=state.listings_count,
            compared_listings_count=state.compared_count,
            platforms=self.repository.list_market_platforms(
                database_session,
                platform_codes=platform_codes,
            ),
        )

    # -- Top products -----------------------------------------------------

    def get_top_products(
        self,
        database_session: Session,
        *,
        organization_id: int,
        user_id: int,
        start_date: date | None,
        end_date: date | None,
        limit: int,
    ) -> TopProductsResponse:
        """Return the best-selling products of the period."""

        self._require_access(
            database_session,
            organization_id=organization_id,
            user_id=user_id,
        )
        window = build_reporting_window(start_date, end_date)
        workspace = self._load_workspace(
            database_session,
            organization_id=organization_id,
            platform_codes=[],
            window=window,
            with_history=False,
        )
        items = self._build_top_products(
            database_session,
            organization_id=organization_id,
            window=window,
            workspace=workspace,
        )

        return TopProductsResponse(
            period=window.period,
            total=len(items),
            items=items[:limit],
            latest_sale_date=self.repository.get_latest_sale_date(
                database_session,
                organization_id=organization_id,
            ),
        )

    def _build_top_products(
        self,
        database_session: Session,
        *,
        organization_id: int,
        window: ReportingWindow,
        workspace: _Workspace,
    ) -> list[TopProductItem]:
        rows = self.repository.list_product_sales(
            database_session,
            organization_id=organization_id,
            previous_start=window.period.previous_start_date,
            start=window.period.start_date,
            end=window.period.end_date,
        )
        items: list[TopProductItem] = []

        for row in rows:
            product = workspace.find(row.business_product_id)

            if product is not None:
                items.append(
                    TopProductItem(
                        product=workspace.reference(product),
                        revenue=row.revenue,
                        units_sold=row.units_sold,
                        previous_revenue=row.previous_revenue,
                        change_percentage=percentage_change(
                            row.revenue,
                            row.previous_revenue,
                        ),
                    )
                )

        return items

    # -- Alerts -----------------------------------------------------------

    def list_alerts(
        self,
        database_session: Session,
        *,
        organization_id: int,
        user_id: int,
        start_date: date | None,
        end_date: date | None,
        platform_codes: Sequence[str],
        alert_type: AlertType | None,
        limit: int,
        offset: int,
    ) -> SmeAlertListResponse:
        """Return stock, price and new-listing alerts, newest first."""

        self._require_access(
            database_session,
            organization_id=organization_id,
            user_id=user_id,
        )
        window = build_reporting_window(start_date, end_date)
        alerts = self._build_alerts(
            database_session,
            organization_id=organization_id,
            platform_codes=platform_codes,
            window=window,
            workspace=self._load_workspace(
                database_session,
                organization_id=organization_id,
                platform_codes=platform_codes,
                window=window,
            ),
            risk_events=self.repository.list_competitor_risk_events(
                database_session,
                organization_id=organization_id,
                platform_codes=platform_codes,
                start=window.start,
                end=window.end,
            ),
        )
        counts: dict[AlertType, int] = {
            "low_stock": 0,
            "price_drop": 0,
            "new_listing": 0,
            "price_risk": 0,
        }

        for alert in alerts:
            counts[alert.type] += 1

        if alert_type is not None:
            alerts = [alert for alert in alerts if alert.type == alert_type]

        return SmeAlertListResponse(
            period=window.period,
            total=len(alerts),
            counts=counts,
            items=alerts[offset:offset + limit],
        )

    def _build_alerts(
        self,
        database_session: Session,
        *,
        organization_id: int,
        platform_codes: Sequence[str],
        window: ReportingWindow,
        workspace: _Workspace,
        risk_events: Sequence,
    ) -> list[SmeAlertItem]:
        alerts: list[SmeAlertItem] = []

        for offer in workspace.offers:
            product = workspace.find(offer.watchlist.business_product_id)

            if product is None:
                continue

            for before, after in price_changes(
                workspace.histories[offer.listing.id],
                window.start,
                window.end,
            ):
                if after.price < before.price:
                    alerts.append(
                        SmeAlertItem(
                            id=f"price_drop:{offer.watchlist.id}:{after.id}",
                            type="price_drop",
                            title="Price drop",
                            message=(
                                f"detected for {product.product.name} on "
                                f"{offer.platform_name}: {after.currency} "
                                f"{before.price:,.0f} to {after.price:,.0f}."
                            ),
                            business_product_id=product.product.id,
                            occurred_at=after.captured_at,
                        )
                    )

        for listing in self.repository.list_new_catalog_listings(
            database_session,
            organization_id=organization_id,
            platform_codes=platform_codes,
            start=window.start,
            end=window.end,
        ):
            product = workspace.find(listing.business_product_id)

            if product is not None:
                alerts.append(
                    SmeAlertItem(
                        id=(
                            f"new_listing:{listing.business_product_id}:"
                            f"{listing.listing_id}"
                        ),
                        type="new_listing",
                        title="New competitor listing",
                        message=(
                            f"found for {product.product.name} on "
                            f"{listing.platform_name}."
                        ),
                        business_product_id=listing.business_product_id,
                        occurred_at=listing.first_seen_at,
                    )
                )

        for event in risk_events:
            if event.created_at >= window.start:
                alerts.append(
                    SmeAlertItem(
                        id=f"price_risk:{event.id}",
                        type="price_risk",
                        title="Price risk:",
                        message=event.body,
                        business_product_id=None,
                        occurred_at=event.created_at,
                    )
                )

        alerts.sort(
            key=lambda alert: alert.occurred_at,
            reverse=True,
        )
        low_stock = [
            item.product
            for item in workspace.products
            if item.product.stock_level <= item.product.reorder_level
        ]

        if low_stock:
            count = len(low_stock)
            alerts.insert(
                0,
                SmeAlertItem(
                    id="low_stock",
                    type="low_stock",
                    title="Low stock alert:",
                    message=(
                        f"{low_stock[0].name} is at or below its reorder "
                        "level."
                        if count == 1
                        else f"{count} items are at or below their reorder "
                        "level."
                    ),
                    business_product_id=(
                        low_stock[0].id if count == 1 else None
                    ),
                    occurred_at=None,
                ),
            )

        return alerts

    # -- Demand forecast and reorder --------------------------------------

    def get_demand_forecast(
        self,
        database_session: Session,
        *,
        organization_id: int,
        user_id: int,
        horizon_days: int,
        category_id: int | None,
    ) -> DemandForecastResponse:
        """Add up the existing per-product forecast for every product."""

        self._require_access(
            database_session,
            organization_id=organization_id,
            user_id=user_id,
        )
        products = self.repository.list_tracked_products(
            database_session,
            organization_id=organization_id,
        )
        sales_by_product = self.repository.list_daily_sales(
            database_session,
            organization_id=organization_id,
        )
        categories = {
            item.category_id: item.category_name
            for item in products
            if item.category_id is not None
        }
        selected = [
            item
            for item in products
            if category_id is None or item.category_id == category_id
        ]
        today = datetime.now(settings.digest_zoneinfo).date()
        days = [
            today + timedelta(days=offset)
            for offset in range(1, horizon_days + 1)
        ]
        daily_totals = [0.0] * horizon_days
        included_sales: list[list[tuple[date, int]]] = []
        methods: dict[str, int] = {}

        for item in selected:
            sales = sales_by_product.get(item.product.id, [])
            advice = self._advise(
                item,
                sales,
                horizon_days=horizon_days,
            )

            if advice is None:
                continue

            included_sales.append(sales)
            method = advice["selected_model_name"]
            methods[method] = methods.get(method, 0) + 1

            for index, units in enumerate(advice["daily_forecast"]):
                daily_totals[index] += units

        total = sum(daily_totals)
        previous_units: int | None = None
        history_end: date | None = None

        if included_sales:
            history_end = max(sales[-1][0] for sales in included_sales)
            window_start = history_end - timedelta(days=horizon_days - 1)

            # Comparing with a window the sales only partly cover would
            # overstate growth.
            if min(sales[0][0] for sales in included_sales) <= window_start:
                previous_units = sum(
                    units
                    for sales in included_sales
                    for sale_date, units in sales
                    if sale_date >= window_start
                )

        return DemandForecastResponse(
            horizon_days=horizon_days,
            available_horizons=FORECAST_HORIZONS,
            category_id=category_id,
            categories=[
                CategoryOption(id=option_id, name=name)
                for option_id, name in sorted(
                    categories.items(),
                    key=lambda option: option[1],
                )
            ],
            total_units=_optional(total) if included_sales else None,
            previous_units=previous_units,
            change_percentage=(
                percentage_change(Decimal(str(total)), previous_units)
                if previous_units is not None
                else None
            ),
            points=(
                [
                    ForecastPoint(day=day, units=_optional(units))
                    for day, units in zip(days, daily_totals)
                ]
                if included_sales
                else []
            ),
            products_included=len(included_sales),
            products_without_enough_sales=(
                len(selected) - len(included_sales)
            ),
            history_end=history_end,
            uses_weekday_pattern=any(
                method in {"last_week", "weekday_mean", "combined", "holt_winters", "sarima", "calendar"}
                for method in methods
            ),
            method_note=_forecast_method_note(methods),
        )

    @staticmethod
    def _advise(
        item: TrackedProduct,
        sales: Sequence[tuple[date, int]],
        *,
        horizon_days: int,
        lead_time_days: int = 7,
        planning_days: int = 7,
        service_level: float = 0.95,
    ) -> dict | None:
        """Run the existing inventory advice; it needs two days of data."""

        if not sales or sales[0][0] == sales[-1][0]:
            return None

        return advise_inventory(
            item.product.id,
            sales=[
                {"sale_date": sale_date, "quantity": units}
                for sale_date, units in sales
            ],
            current_stock=item.product.stock_level,
            lead_time_days=lead_time_days,
            service_level=service_level,
            planning_days=planning_days,
            horizon_days=horizon_days,
            demand_series_label="sales_records",
            stock_source="business_products.stock_level",
            stored_reorder_level=item.product.reorder_level,
            is_active=item.product.is_active,
            forecast_method="auto",
            as_of=datetime.now(settings.digest_zoneinfo).date(),
        )

    def list_reorder_recommendations(
        self,
        database_session: Session,
        *,
        organization_id: int,
        user_id: int,
        lead_time_days: int,
        planning_days: int,
        service_level: float,
        horizon_days: int,
    ) -> ReorderResponse:
        """Return products to reorder, the soonest to run out first."""

        self._require_access(
            database_session,
            organization_id=organization_id,
            user_id=user_id,
        )
        products = self.repository.list_tracked_products(
            database_session,
            organization_id=organization_id,
        )
        sales_by_product = self.repository.list_daily_sales(
            database_session,
            organization_id=organization_id,
        )
        images = self.repository.get_primary_images(
            database_session,
            [
                item.product.canonical_product_id
                for item in products
                if item.product.canonical_product_id is not None
            ],
        )
        workspace = _Workspace(
            products,
            images,
            [],
            {},
            datetime.now(timezone.utc),
        )
        items: list[ReorderItem] = []

        for item in products:
            product = item.product
            below_stored_level = product.stock_level <= product.reorder_level
            advice = self._advise(
                item,
                sales_by_product.get(product.id, []),
                horizon_days=horizon_days,
                lead_time_days=lead_time_days,
                planning_days=planning_days,
                service_level=service_level,
            )

            if advice is None:
                if below_stored_level:
                    items.append(
                        ReorderItem(
                            product=workspace.reference(item),
                            current_stock=product.stock_level,
                            stored_reorder_level=product.reorder_level,
                            forecast_demand=None,
                            average_daily_demand=None,
                            safety_stock=None,
                            reorder_point=None,
                            recommended_stock=None,
                            suggested_order_quantity=None,
                            days_of_cover=None,
                            reason=(
                                "Stock is at or below your reorder level. "
                                "Import sales from at least two days to get "
                                "a suggested quantity."
                            ),
                        )
                    )

                continue

            needs_stock = advice["stock_status"] != "above_reorder_point"

            if not needs_stock and not below_stored_level:
                continue

            average = advice["average_daily_demand"]
            # Days of cover follow the forecast, not the all-time average.
            forecast_per_day = advice["expected_units"] / horizon_days
            items.append(
                ReorderItem(
                    product=workspace.reference(item),
                    current_stock=product.stock_level,
                    stored_reorder_level=product.reorder_level,
                    forecast_demand=_optional(advice["expected_units"]),
                    average_daily_demand=_optional(average, CENT),
                    safety_stock=_optional(advice["safety_stock"]),
                    reorder_point=_optional(advice["reorder_point"]),
                    recommended_stock=_optional(
                        advice["recommended_stock"],
                    ),
                    suggested_order_quantity=ceil(
                        advice["recommended_order_quantity"],
                    ),
                    days_of_cover=(
                        _optional(product.stock_level / forecast_per_day)
                        if forecast_per_day > 0
                        else None
                    ),
                    reason=(
                        "Stock is at or below the reorder point calculated "
                        f"for a {lead_time_days}-day lead time."
                        if needs_stock
                        else "Stock is at or below your reorder level, but "
                        "it is above the reorder point calculated from "
                        "your sales."
                    ),
                )
            )

        items.sort(
            key=lambda reorder: (
                reorder.days_of_cover is None,
                reorder.days_of_cover or Decimal("0"),
                reorder.product.name,
            ),
        )

        return ReorderResponse(
            lead_time_days=lead_time_days,
            planning_days=planning_days,
            service_level=service_level,
            horizon_days=horizon_days,
            total=len(items),
            items=items,
        )

    # -- Pricing advisor --------------------------------------------------

    def get_pricing_overview(
        self,
        database_session: Session,
        *,
        organization_id: int,
        user_id: int,
        start_date: date | None,
        end_date: date | None,
        platform_codes: Sequence[str],
    ) -> PricingOverviewResponse:
        """Score every monitored SKU and recommend a price action."""

        self._require_access(
            database_session,
            organization_id=organization_id,
            user_id=user_id,
        )
        window = build_reporting_window(start_date, end_date)
        workspace = self._load_workspace(
            database_session,
            organization_id=organization_id,
            platform_codes=platform_codes,
            window=window,
        )
        items: list[PricingItem] = []
        scores: list[Decimal] = []
        compared_scores: list[tuple[int, int]] = []

        for item in workspace.products:
            offers = workspace.offers_by_product.get(item.product.id)

            if not offers:
                continue

            pricing = self._build_pricing_item(workspace, item, offers)
            items.append(pricing)

            if pricing.score is None:
                continue

            scores.append(Decimal(pricing.score))
            earlier_prices = workspace.available_prices(item, window.start)

            if earlier_prices:
                compared_scores.append(
                    (
                        pricing.score,
                        calculate_score(
                            item.product.selling_price,
                            earlier_prices,
                        ),
                    )
                )

        average_score = (
            int(_quantize(_mean(scores), Decimal("1"))) if scores else None
        )
        # Scores always use today's prices, so a change is only meaningful
        # when the selected dates end today.
        score_change = (
            int(
                _quantize(
                    _mean(
                        [
                            Decimal(now - before)
                            for now, before in compared_scores
                        ]
                    ),
                    Decimal("1"),
                )
            )
            if compared_scores and window.period.is_current
            else None
        )
        first_monitored = sorted(
            min(offer.watchlist.created_at for offer in offers)
            for offers in workspace.offers_by_product.values()
        )
        monitored = bisect_left(first_monitored, window.end)
        histories = [
            workspace.histories[offer.listing.id]
            for offer in workspace.unique_offers
        ]
        change_count = sum(
            len(price_changes(history, window.start, window.end))
            for history in histories
        )
        previous_change_count = sum(
            len(price_changes(history, window.previous_start, window.start))
            for history in histories
        )
        counts = {
            name: sum(item.recommendation == name for item in items)
            for name in (
                "increase",
                "hold",
                "decrease",
                "at_risk",
                "no_data",
            )
        }

        return PricingOverviewResponse(
            period=window.period,
            average_score=average_score,
            average_score_label=score_label(average_score),
            average_score_change=score_change,
            monitored_skus=monitored,
            monitored_skus_change=(
                monitored - bisect_left(first_monitored, window.start)
            ),
            price_changes=change_count,
            price_changes_change=change_count - previous_change_count,
            at_risk_skus=counts["at_risk"],
            score_note=SCORE_NOTE,
            summary=RecommendationSummary(
                total=len(items),
                opportunities=counts["increase"] + counts["decrease"],
                **counts,
            ),
            tip_product_id=self._pick_tip(items),
            items=items,
        )

    @staticmethod
    def _build_pricing_item(
        workspace: _Workspace,
        item: TrackedProduct,
        offers: Sequence[MonitoredListing],
    ) -> PricingItem:
        product = item.product
        own_price = product.selling_price
        evaluation = evaluate_pricing(
            own_price=own_price,
            cost_price=product.cost_price,
            competitors=[
                (
                    offer.listing.current_price,
                    offer.watchlist.risk_threshold_percentage,
                )
                for offer in workspace.comparable_offers(item)
                if offer.listing.is_available
            ],
        )

        return PricingItem(
            product=workspace.reference(item),
            own_price=own_price,
            cost_price=product.cost_price,
            margin_percentage=(
                _quantize(
                    (own_price - product.cost_price) / own_price * HUNDRED,
                    TENTH,
                )
                if own_price and product.cost_price is not None
                else None
            ),
            market_average_price=evaluation.market_average,
            lowest_competitor_price=evaluation.lowest,
            price_gap=evaluation.gap,
            price_gap_percentage=evaluation.gap_percentage,
            score=evaluation.score,
            score_label=score_label(evaluation.score),
            recommendation=evaluation.recommendation,
            reason=evaluation.reason,
            suggested_price_min=evaluation.suggested_min,
            suggested_price_max=evaluation.suggested_max,
            competitors=[
                CompetitorOffer(
                    watchlist_id=offer.watchlist.id,
                    listing_id=offer.listing.id,
                    title=offer.listing.title,
                    product_url=offer.listing.product_url,
                    platform=offer.platform_name,
                    seller=offer.seller_name,
                    price=offer.listing.current_price,
                    currency=offer.listing.currency,
                    is_available=offer.listing.is_available,
                    alert_threshold_percentage=(
                        offer.watchlist.risk_threshold_percentage
                    ),
                )
                for offer in offers
            ],
        )

    @staticmethod
    def _pick_tip(items: Sequence[PricingItem]) -> int | None:
        """Pick the largest price gap that has a suggested price."""

        candidates = [
            item for item in items if item.suggested_price_max is not None
        ]

        if not candidates:
            return None

        return max(
            candidates,
            key=lambda item: abs(item.price_gap_percentage),
        ).product.business_product_id

    def get_competitor_movements(
        self,
        database_session: Session,
        *,
        organization_id: int,
        user_id: int,
        days: int,
        platform_codes: Sequence[str],
    ) -> CompetitorMovementsResponse:
        """Return price changes per competitor, most active first."""

        self._require_access(
            database_session,
            organization_id=organization_id,
            user_id=user_id,
        )
        today = datetime.now(settings.digest_zoneinfo).date()
        window = build_reporting_window(today - timedelta(days=days - 1), today)
        workspace = self._load_workspace(
            database_session,
            organization_id=organization_id,
            platform_codes=platform_codes,
            window=window,
        )
        groups: dict[tuple[str, str], list[MonitoredListing]] = {}

        for offer in workspace.unique_offers:
            groups.setdefault(
                (_competitor_name(offer), offer.platform_name),
                [],
            ).append(offer)

        items: list[CompetitorMovementItem] = []

        for (competitor, platform), offers in groups.items():
            trend = self._build_price_index(workspace, window, offers)
            last_value = next(
                (
                    point.value
                    for point in reversed(trend)
                    if point.value is not None
                ),
                None,
            )
            items.append(
                CompetitorMovementItem(
                    competitor=competitor,
                    platform=platform,
                    listings=len(offers),
                    price_changes=sum(
                        len(
                            price_changes(
                                workspace.histories[offer.listing.id],
                                window.start,
                                window.end,
                            )
                        )
                        for offer in offers
                    ),
                    average_change_percentage=(
                        _quantize(last_value - HUNDRED, TENTH)
                        if last_value is not None
                        else None
                    ),
                    trend=trend,
                )
            )

        items.sort(
            key=lambda item: (
                -item.price_changes,
                item.competitor,
                item.platform,
            ),
        )

        return CompetitorMovementsResponse(
            period=window.period,
            items=items,
        )

    @staticmethod
    def _build_price_index(
        workspace: _Workspace,
        window: ReportingWindow,
        offers: Sequence[MonitoredListing],
    ) -> list[DailyValue]:
        """Return the average price as a percentage of the starting price.

        Only listings already in stock at the start are used, because a
        listing that appears later has no starting price to compare with.
        """

        base_prices = {
            offer.listing.id: price
            for offer in offers
            if (price := workspace.price_at(offer, window.start)) is not None
        }

        if not base_prices:
            return []

        trend: list[DailyValue] = []

        for day, day_end in window.days():
            ratios = [
                price / base_prices[offer.listing.id] * HUNDRED
                for offer in offers
                if offer.listing.id in base_prices
                and (price := workspace.price_at(offer, day_end)) is not None
            ]
            trend.append(
                DailyValue(
                    day=day,
                    value=_quantize(_mean(ratios)) if ratios else None,
                )
            )

        return trend

    def get_price_movement(
        self,
        database_session: Session,
        *,
        organization_id: int,
        user_id: int,
        product_id: int,
        start_date: date | None,
        end_date: date | None,
        platform_codes: Sequence[str],
    ) -> PriceMovementResponse:
        """Return daily closing prices of one product's competitors."""

        self._require_access(
            database_session,
            organization_id=organization_id,
            user_id=user_id,
        )
        window = build_reporting_window(start_date, end_date)
        workspace = self._load_workspace(
            database_session,
            organization_id=organization_id,
            platform_codes=platform_codes,
            window=window,
        )
        item = workspace.find(product_id)

        if item is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="The requested business product was not found.",
            )

        # Offers are already sorted by price; stock comes first on the chart.
        charted = sorted(
            workspace.comparable_offers(item),
            key=lambda offer: not offer.listing.is_available,
        )[:CHART_COMPETITOR_COUNT]
        series: list[PriceMovementSeries] = []
        used_names: dict[str, int] = {}

        for offer in charted:
            name = _competitor_name(offer)
            used_names[name] = used_names.get(name, 0) + 1
            series.append(
                PriceMovementSeries(
                    listing_id=offer.listing.id,
                    name=(
                        name
                        if used_names[name] == 1
                        else f"{name} ({used_names[name]})"
                    ),
                    platform=offer.platform_name,
                )
            )

        points: list[PriceMovementPoint] = []

        for day, day_end in window.days():
            prices = workspace.available_prices(item, day_end)
            points.append(
                PriceMovementPoint(
                    day=day,
                    market_average=(
                        _quantize(_mean(prices)) if prices else None
                    ),
                    competitors={
                        offer.listing.id: workspace.price_at(offer, day_end)
                        for offer in charted
                    },
                )
            )

        return PriceMovementResponse(
            period=window.period,
            product=workspace.reference(item),
            own_price=item.product.selling_price,
            series=series,
            points=points,
        )

    # -- Search -----------------------------------------------------------

    def search(
        self,
        database_session: Session,
        *,
        organization_id: int,
        user_id: int,
        query: str,
    ) -> SmeSearchResponse:
        """Search the organization's SKUs, categories and competitors."""

        self._require_access(
            database_session,
            organization_id=organization_id,
            user_id=user_id,
        )
        window = build_reporting_window(None, None)
        workspace = self._load_workspace(
            database_session,
            organization_id=organization_id,
            platform_codes=[],
            window=window,
            with_history=False,
        )
        term = query.strip().lower()

        def matches(*values: str | None) -> bool:
            return any(term in value.lower() for value in values if value)

        products = [
            SmeSearchProduct(
                product=workspace.reference(item),
                is_monitored=item.product.id in workspace.offers_by_product,
            )
            for item in workspace.products
            if matches(
                item.product.name,
                item.product.sku,
                item.category_name,
            )
        ]
        categories = {
            item.category_id: item.category_name
            for item in workspace.products
            if item.category_id is not None and matches(item.category_name)
        }
        competitors: dict[tuple[str, str], int] = {}

        for offer in workspace.unique_offers:
            if matches(
                offer.seller_name,
                offer.platform_name,
                offer.listing.title,
            ):
                key = (_competitor_name(offer), offer.platform_name)
                competitors[key] = competitors.get(key, 0) + 1

        return SmeSearchResponse(
            query=query.strip(),
            products=products[:SEARCH_RESULT_COUNT],
            categories=[
                CategoryOption(id=category_id, name=name)
                for category_id, name in categories.items()
            ][:SEARCH_RESULT_COUNT],
            competitors=[
                SmeSearchCompetitor(
                    name=name,
                    platform=platform,
                    listings=count,
                )
                for (name, platform), count in competitors.items()
            ][:SEARCH_RESULT_COUNT],
        )
