"""Response schemas for the SME workspace dashboards.

Every figure is calculated from stored records. A value VEXTRO has no history
for is returned as null, so the client can say so instead of showing a number.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel


ScoreLabel = Literal["good", "below_average", "poor"]
PricingRecommendation = Literal[
    "increase",
    "hold",
    "decrease",
    "at_risk",
    "no_data",
]
AlertType = Literal[
    "low_stock",
    "price_drop",
    "new_listing",
    "price_risk",
]


class DashboardPeriod(BaseModel):
    """Reporting window and the equally long window before it."""

    start_date: date
    end_date: date
    previous_start_date: date
    previous_end_date: date
    days: int
    is_current: bool


class ProductReference(BaseModel):
    """The SME's own product as it is shown in every dashboard list."""

    business_product_id: int
    name: str
    sku: str | None
    category_id: int | None
    category_name: str | None
    image_url: str | None
    currency: str


class DailyValue(BaseModel):
    """One point of a daily sparkline."""

    day: date
    value: Decimal | None


class DashboardMetric(BaseModel):
    """One KPI card. Change and trend are null when there is no history."""

    value: int
    previous_value: int | None
    change_percentage: Decimal | None
    trend: list[DailyValue]
    note: str


class DashboardMetrics(BaseModel):
    tracked_skus: DashboardMetric
    competitor_listings: DashboardMetric
    low_stock_items: DashboardMetric
    pricing_alerts: DashboardMetric


class PricingGapItem(BaseModel):
    """Own price against the lowest available monitored competitor."""

    product: ProductReference
    own_price: Decimal
    lowest_competitor_price: Decimal
    lowest_competitor_platform: str
    lowest_competitor_seller: str | None
    price_gap_percentage: Decimal
    trend: list[DailyValue]


class TopProductItem(BaseModel):
    """Sales of one product in the period and the window before it."""

    product: ProductReference
    revenue: Decimal
    units_sold: int
    previous_revenue: Decimal
    change_percentage: Decimal | None


class TopProductsResponse(BaseModel):
    period: DashboardPeriod
    total: int
    items: list[TopProductItem]
    latest_sale_date: date | None


class MarketMetric(BaseModel):
    """A market-wide figure with its change over the same listings."""

    value: Decimal | None
    change: Decimal | None


class MarketSnapshot(BaseModel):
    average_discount_percentage: MarketMetric
    out_of_stock_percentage: MarketMetric
    new_listings: int
    new_listings_change_percentage: Decimal | None
    listings_count: int
    compared_listings_count: int
    platforms: list[str]


class SmeAlertItem(BaseModel):
    """One alert. Stock alerts have no time because stock has no history."""

    id: str
    type: AlertType
    title: str
    message: str
    business_product_id: int | None
    occurred_at: datetime | None


class SmeAlertListResponse(BaseModel):
    period: DashboardPeriod
    total: int
    counts: dict[AlertType, int]
    items: list[SmeAlertItem]


class SmeDashboardResponse(BaseModel):
    period: DashboardPeriod
    metrics: DashboardMetrics
    pricing_gap_total: int
    pricing_gaps: list[PricingGapItem]
    recent_alerts: list[SmeAlertItem]
    top_products: list[TopProductItem]
    latest_sale_date: date | None
    market_snapshot: MarketSnapshot


class ForecastPoint(BaseModel):
    day: date
    units: Decimal


class CategoryOption(BaseModel):
    id: int
    name: str


class DemandForecastResponse(BaseModel):
    horizon_days: Literal[7, 14, 30]
    available_horizons: list[int]
    category_id: int | None
    categories: list[CategoryOption]
    total_units: Decimal | None
    previous_units: int | None
    change_percentage: Decimal | None
    points: list[ForecastPoint]
    products_included: int
    products_without_enough_sales: int
    history_end: date | None
    uses_weekday_pattern: bool
    method_note: str


class ReorderItem(BaseModel):
    """A reorder suggestion. It never places or records an order."""

    product: ProductReference
    current_stock: int
    stored_reorder_level: int
    forecast_demand: Decimal | None
    average_daily_demand: Decimal | None
    safety_stock: Decimal | None
    reorder_point: Decimal | None
    recommended_stock: Decimal | None
    suggested_order_quantity: int | None
    days_of_cover: Decimal | None
    reason: str


class ReorderResponse(BaseModel):
    lead_time_days: int
    planning_days: int
    service_level: float
    horizon_days: int
    total: int
    items: list[ReorderItem]


class CompetitorOffer(BaseModel):
    """One monitored competitor listing of an SME product."""

    watchlist_id: int
    listing_id: int
    title: str
    product_url: str
    platform: str
    seller: str | None
    price: Decimal
    currency: str
    is_available: bool
    alert_threshold_percentage: Decimal


class PricingItem(BaseModel):
    """Competitive position and recommendation for one monitored SKU."""

    product: ProductReference
    own_price: Decimal | None
    cost_price: Decimal | None
    margin_percentage: Decimal | None
    market_average_price: Decimal | None
    lowest_competitor_price: Decimal | None
    price_gap: Decimal | None
    price_gap_percentage: Decimal | None
    score: int | None
    score_label: ScoreLabel | None
    recommendation: PricingRecommendation
    reason: str
    suggested_price_min: Decimal | None
    suggested_price_max: Decimal | None
    competitors: list[CompetitorOffer]


class RecommendationSummary(BaseModel):
    """Counts of mutually exclusive recommendations."""

    total: int
    increase: int
    hold: int
    decrease: int
    at_risk: int
    no_data: int
    opportunities: int


class PricingOverviewResponse(BaseModel):
    period: DashboardPeriod
    average_score: int | None
    average_score_label: ScoreLabel | None
    average_score_change: int | None
    monitored_skus: int
    monitored_skus_change: int
    price_changes: int
    price_changes_change: int
    at_risk_skus: int
    score_note: str
    summary: RecommendationSummary
    tip_product_id: int | None
    items: list[PricingItem]


class CompetitorMovementItem(BaseModel):
    """Price changes of one competitor across its monitored listings."""

    competitor: str
    platform: str
    listings: int
    price_changes: int
    average_change_percentage: Decimal | None
    trend: list[DailyValue]


class CompetitorMovementsResponse(BaseModel):
    period: DashboardPeriod
    items: list[CompetitorMovementItem]


class PriceMovementSeries(BaseModel):
    listing_id: int
    name: str
    platform: str


class PriceMovementPoint(BaseModel):
    day: date
    market_average: Decimal | None
    competitors: dict[int, Decimal | None]


class PriceMovementResponse(BaseModel):
    """Daily closing prices. Own price has no history, so it is one value."""

    period: DashboardPeriod
    product: ProductReference
    own_price: Decimal | None
    series: list[PriceMovementSeries]
    points: list[PriceMovementPoint]


class SmeSearchProduct(BaseModel):
    product: ProductReference
    is_monitored: bool


class SmeSearchCompetitor(BaseModel):
    name: str
    platform: str
    listings: int


class SmeSearchResponse(BaseModel):
    query: str
    products: list[SmeSearchProduct]
    categories: list[CategoryOption]
    competitors: list[SmeSearchCompetitor]
