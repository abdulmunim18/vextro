"""Response schemas for the consumer workspace.

Every figure comes from stored offers and price history. A value that has no
record is null, so the client can say so instead of showing a number.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from app.schemas.sme_dashboard import (
    DailyValue,
    DashboardMetric,
    DashboardPeriod,
)


class ConsumerProduct(BaseModel):
    """A catalog product as the consumer screens show it."""

    id: int
    name: str
    image_url: str | None
    category_name: str | None
    category_slug: str | None
    brand_name: str | None


class ConsumerMetrics(BaseModel):
    tracked_products: DashboardMetric
    active_alerts: DashboardMetric
    price_drops: DashboardMetric


class ConsumerDashboardResponse(BaseModel):
    period: DashboardPeriod
    metrics: ConsumerMetrics
    triggered_alerts: int
    paused_alerts: int
    notifications_sent: int


class PriceDropItem(BaseModel):
    """One recorded price drop.

    Offers of one seller that dropped between the same prices on the same
    day (one per color, for example) count as one drop.
    """

    id: int
    product: ConsumerProduct
    platform: str
    platform_code: str
    seller: str | None
    old_price: Decimal
    new_price: Decimal
    drop_percentage: Decimal
    currency: str
    offers: int
    # False when every one of these offers changed price or sold out since.
    is_current: bool
    occurred_at: datetime


class PriceDropsResponse(BaseModel):
    scope: Literal["tracked", "market"]
    period: DashboardPeriod
    total: int
    items: list[PriceDropItem]


class TrackedProductItem(BaseModel):
    """A product the consumer saved or set an active alert on."""

    product: ConsumerProduct
    lowest_price: Decimal | None
    currency: str
    platform: str | None
    platform_code: str | None
    change_percentage: Decimal | None
    available_offers: int
    trend: list[DailyValue]
    is_watchlisted: bool
    active_alerts: int
    tracked_since: datetime
    last_checked_at: datetime | None


class TrackedProductsResponse(BaseModel):
    period: DashboardPeriod
    total: int
    items: list[TrackedProductItem]


class ConsumerAlertItem(BaseModel):
    """A price alert with the product and price it is watching."""

    id: int
    target_type: Literal["product", "listing"]
    product: ConsumerProduct | None
    listing_title: str | None
    target_price: Decimal
    currency: str
    current_price: Decimal | None
    platform: str | None
    platform_code: str | None
    # How far the current price is above the target; negative is below it.
    gap_percentage: Decimal | None
    is_active: bool
    is_triggered: bool
    notification_count: int
    created_at: datetime
    triggered_at: datetime | None
    last_checked_at: datetime | None


class ConsumerAlertsResponse(BaseModel):
    total: int
    items: list[ConsumerAlertItem]


class TrendPlatform(BaseModel):
    code: str
    name: str


class TrendPoint(BaseModel):
    """The lowest in-stock price at the end of one day."""

    day: date
    lowest: Decimal | None
    prices: dict[str, Decimal | None]


class DatedPrice(BaseModel):
    price: Decimal
    day: date


class CurrentOffer(BaseModel):
    price: Decimal
    platform: str
    platform_code: str


class ProductPriceTrendResponse(BaseModel):
    """Daily lowest in-stock prices of one product."""

    period: DashboardPeriod
    product: ConsumerProduct
    currency: str
    current: CurrentOffer | None
    week_change_percentage: Decimal | None
    history_start: date | None
    platforms: list[TrendPlatform]
    points: list[TrendPoint]
    average_price: Decimal | None
    lowest: DatedPrice | None
    highest: DatedPrice | None
    change_amount: Decimal | None
    change_percentage: Decimal | None


class MarketplaceOverviewItem(BaseModel):
    code: str
    name: str
    base_url: str
    listings: int
    available_listings: int
    products: int
    rated_listings: int
    average_discount_percentage: Decimal | None
    last_checked_at: datetime | None


class MarketplaceOverviewResponse(BaseModel):
    total_listings: int
    items: list[MarketplaceOverviewItem]
