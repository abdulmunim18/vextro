"""Read-only API routes behind the consumer workspace."""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.api.dependencies.roles import consumer_only
from app.core.database import get_db
from app.models.user import User
from app.schemas.consumer_insights import (
    ConsumerAlertsResponse,
    ConsumerDashboardResponse,
    MarketplaceOverviewResponse,
    PriceDropsResponse,
    ProductPriceTrendResponse,
    TrackedProductsResponse,
)
from app.services.consumer_insights_service import ConsumerInsightsService


router = APIRouter(prefix="/api/v1", tags=["consumer-insights"])

consumer_insights_service = ConsumerInsightsService()

StartDate = Annotated[date | None, Query()]
EndDate = Annotated[date | None, Query()]
PlatformCodes = Annotated[
    list[Annotated[str, Query(max_length=50)]],
    Query(max_length=20, description="Platform codes; empty means all."),
]


@router.get(
    "/consumer/dashboard",
    response_model=ConsumerDashboardResponse,
)
def read_consumer_dashboard(
    start_date: StartDate = None,
    end_date: EndDate = None,
    platforms: PlatformCodes = [],
    current_user: User = Depends(consumer_only),
    database_session: Session = Depends(get_db),
) -> ConsumerDashboardResponse:
    """Return the dashboard figures for the selected dates."""

    return consumer_insights_service.get_dashboard(
        database_session,
        user_id=current_user.id,
        start_date=start_date,
        end_date=end_date,
        platform_codes=platforms,
    )


@router.get("/consumer/price-drops", response_model=PriceDropsResponse)
def read_price_drops(
    scope: Annotated[Literal["tracked", "market"], Query()] = "tracked",
    start_date: StartDate = None,
    end_date: EndDate = None,
    platforms: PlatformCodes = [],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    current_user: User = Depends(consumer_only),
    database_session: Session = Depends(get_db),
) -> PriceDropsResponse:
    """Return price drops on tracked products or the whole market."""

    return consumer_insights_service.list_price_drops(
        database_session,
        user_id=current_user.id,
        scope=scope,
        start_date=start_date,
        end_date=end_date,
        platform_codes=platforms,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/consumer/tracked-products",
    response_model=TrackedProductsResponse,
)
def read_tracked_products(
    platforms: PlatformCodes = [],
    current_user: User = Depends(consumer_only),
    database_session: Session = Depends(get_db),
) -> TrackedProductsResponse:
    """Return saved products and products with an active alert."""

    return consumer_insights_service.list_tracked_products(
        database_session,
        user_id=current_user.id,
        platform_codes=platforms,
    )


@router.get(
    "/consumer/price-alerts",
    response_model=ConsumerAlertsResponse,
)
def read_consumer_alerts(
    current_user: User = Depends(consumer_only),
    database_session: Session = Depends(get_db),
) -> ConsumerAlertsResponse:
    """Return the consumer's alerts with their current prices."""

    return consumer_insights_service.list_alerts(
        database_session,
        user_id=current_user.id,
    )


@router.get(
    "/products/{product_id}/price-trend",
    response_model=ProductPriceTrendResponse,
)
def read_product_price_trend(
    product_id: Annotated[int, Path(ge=1)],
    start_date: StartDate = None,
    end_date: EndDate = None,
    platforms: PlatformCodes = [],
    database_session: Session = Depends(get_db),
) -> ProductPriceTrendResponse:
    """Return daily lowest prices of one product by marketplace."""

    return consumer_insights_service.get_price_trend(
        database_session,
        product_id=product_id,
        start_date=start_date,
        end_date=end_date,
        platform_codes=platforms,
    )


@router.get(
    "/marketplaces/overview",
    response_model=MarketplaceOverviewResponse,
)
def read_marketplace_overview(
    database_session: Session = Depends(get_db),
) -> MarketplaceOverviewResponse:
    """Return what VEXTRO tracks on each marketplace."""

    return consumer_insights_service.list_marketplaces(database_session)
