"""Read-only API routes behind the SME workspace dashboards."""

import logging
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BeforeValidator
from sqlalchemy.orm import Session

from app.api.dependencies.roles import sme_only
from app.core.database import get_db
from app.models.user import User
from app.schemas.sme_dashboard import (
    AlertType,
    CompetitorMovementsResponse,
    DemandForecastResponse,
    PriceMovementResponse,
    PricingOverviewResponse,
    ReorderResponse,
    SmeAlertListResponse,
    SmeDashboardResponse,
    SmeSearchResponse,
    TopProductsResponse,
)
from app.services.sme_dashboard_service import SMEDashboardService
from app.services.smart_inventory_service import InventoryServiceError


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/sme/organizations/{organization_id}",
    tags=["sme-dashboard"],
)

sme_dashboard_service = SMEDashboardService()


def _query_int(value: object) -> object:
    """Turn a query-string integer into an int before a literal check."""

    if isinstance(value, str) and value.strip().isdigit():
        return int(value)
    return value


OrganizationId = Annotated[int, Path(ge=1)]
StartDate = Annotated[date | None, Query()]
EndDate = Annotated[date | None, Query()]
PlatformCodes = Annotated[
    list[Annotated[str, Query(max_length=50)]],
    Query(max_length=20, description="Platform codes; empty means all."),
]
HorizonDays = Annotated[
    Literal[7, 14, 30],
    BeforeValidator(_query_int),
    Query(),
]


def _inventory_error(error: InventoryServiceError) -> HTTPException:
    logger.warning("The demand calculation failed: %s", error)
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail=str(error),
    )


@router.get("/dashboard", response_model=SmeDashboardResponse)
def read_dashboard(
    organization_id: OrganizationId,
    start_date: StartDate = None,
    end_date: EndDate = None,
    platforms: PlatformCodes = [],
    current_user: User = Depends(sme_only),
    database_session: Session = Depends(get_db),
) -> SmeDashboardResponse:
    """Return the Overview figures for the selected dates."""

    return sme_dashboard_service.get_dashboard(
        database_session,
        organization_id=organization_id,
        user_id=current_user.id,
        start_date=start_date,
        end_date=end_date,
        platform_codes=platforms,
    )


@router.get("/top-products", response_model=TopProductsResponse)
def read_top_products(
    organization_id: OrganizationId,
    start_date: StartDate = None,
    end_date: EndDate = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    current_user: User = Depends(sme_only),
    database_session: Session = Depends(get_db),
) -> TopProductsResponse:
    """Return the best-selling products for the selected dates."""

    return sme_dashboard_service.get_top_products(
        database_session,
        organization_id=organization_id,
        user_id=current_user.id,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
    )


@router.get("/alerts", response_model=SmeAlertListResponse)
def read_alerts(
    organization_id: OrganizationId,
    start_date: StartDate = None,
    end_date: EndDate = None,
    platforms: PlatformCodes = [],
    alert_type: Annotated[AlertType | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    current_user: User = Depends(sme_only),
    database_session: Session = Depends(get_db),
) -> SmeAlertListResponse:
    """Return stock, price and new-listing alerts for the dates."""

    return sme_dashboard_service.list_alerts(
        database_session,
        organization_id=organization_id,
        user_id=current_user.id,
        start_date=start_date,
        end_date=end_date,
        platform_codes=platforms,
        alert_type=alert_type,
        limit=limit,
        offset=offset,
    )


@router.get("/demand-forecast", response_model=DemandForecastResponse)
def read_demand_forecast(
    organization_id: OrganizationId,
    horizon_days: HorizonDays = 30,
    category_id: Annotated[int | None, Query(ge=1)] = None,
    current_user: User = Depends(sme_only),
    database_session: Session = Depends(get_db),
) -> DemandForecastResponse:
    """Return the combined demand estimate from imported sales."""

    try:
        return sme_dashboard_service.get_demand_forecast(
            database_session,
            organization_id=organization_id,
            user_id=current_user.id,
            horizon_days=horizon_days,
            category_id=category_id,
        )
    except InventoryServiceError as error:
        raise _inventory_error(error) from error


@router.get("/reorder-recommendations", response_model=ReorderResponse)
def read_reorder_recommendations(
    organization_id: OrganizationId,
    lead_time_days: Annotated[int, Query(ge=0, le=365)] = 7,
    planning_days: Annotated[int, Query(ge=0, le=90)] = 7,
    service_level: Annotated[float, Query(gt=0, lt=1)] = 0.95,
    horizon_days: HorizonDays = 30,
    current_user: User = Depends(sme_only),
    database_session: Session = Depends(get_db),
) -> ReorderResponse:
    """Return products to reorder. No order is placed or saved."""

    try:
        return sme_dashboard_service.list_reorder_recommendations(
            database_session,
            organization_id=organization_id,
            user_id=current_user.id,
            lead_time_days=lead_time_days,
            planning_days=planning_days,
            service_level=service_level,
            horizon_days=horizon_days,
        )
    except InventoryServiceError as error:
        raise _inventory_error(error) from error


@router.get("/pricing-overview", response_model=PricingOverviewResponse)
def read_pricing_overview(
    organization_id: OrganizationId,
    start_date: StartDate = None,
    end_date: EndDate = None,
    platforms: PlatformCodes = [],
    current_user: User = Depends(sme_only),
    database_session: Session = Depends(get_db),
) -> PricingOverviewResponse:
    """Return the score and recommendation of every monitored SKU."""

    return sme_dashboard_service.get_pricing_overview(
        database_session,
        organization_id=organization_id,
        user_id=current_user.id,
        start_date=start_date,
        end_date=end_date,
        platform_codes=platforms,
    )


@router.get(
    "/competitor-movements",
    response_model=CompetitorMovementsResponse,
)
def read_competitor_movements(
    organization_id: OrganizationId,
    days: Annotated[int, Query(ge=1, le=90)] = 7,
    platforms: PlatformCodes = [],
    current_user: User = Depends(sme_only),
    database_session: Session = Depends(get_db),
) -> CompetitorMovementsResponse:
    """Return recent price changes of each monitored competitor."""

    return sme_dashboard_service.get_competitor_movements(
        database_session,
        organization_id=organization_id,
        user_id=current_user.id,
        days=days,
        platform_codes=platforms,
    )


@router.get(
    "/products/{product_id}/price-movement",
    response_model=PriceMovementResponse,
)
def read_price_movement(
    organization_id: OrganizationId,
    product_id: Annotated[int, Path(ge=1)],
    start_date: StartDate = None,
    end_date: EndDate = None,
    platforms: PlatformCodes = [],
    current_user: User = Depends(sme_only),
    database_session: Session = Depends(get_db),
) -> PriceMovementResponse:
    """Return daily competitor prices for one product."""

    return sme_dashboard_service.get_price_movement(
        database_session,
        organization_id=organization_id,
        user_id=current_user.id,
        product_id=product_id,
        start_date=start_date,
        end_date=end_date,
        platform_codes=platforms,
    )


@router.get("/search", response_model=SmeSearchResponse)
def search_workspace(
    organization_id: OrganizationId,
    q: Annotated[str, Query(min_length=2, max_length=100)],
    current_user: User = Depends(sme_only),
    database_session: Session = Depends(get_db),
) -> SmeSearchResponse:
    """Search the organization's SKUs, categories and competitors."""

    return sme_dashboard_service.search(
        database_session,
        organization_id=organization_id,
        user_id=current_user.id,
        query=q,
    )
