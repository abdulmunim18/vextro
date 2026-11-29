"""Smart inventory for an authenticated SME, and internal inference.

GET /api/v1/sme/organizations/{organization_id}/products/{product_id}/inventory-advice
uses the SME access token and the existing organization check. It reads
business_products and sales_records. It does not write reorder_level.

POST /api/v1/internal/ml/inventory/infer uses X-Ingestion-Key. The demand
series is in the request, or it is one saved synthetic product. The route
does not open the database.
"""

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BeforeValidator
from sqlalchemy.orm import Session

from app.api.dependencies.ingestion import require_ingestion_key
from app.api.dependencies.roles import sme_only
from app.core.database import get_db
from app.models.user import User
from app.schemas.smart_inventory import InventoryInferRequest, SmartInventoryResponse
from app.services.smart_inventory_service import InventoryServiceError, advise_for_organization, advise_inventory

logger = logging.getLogger(__name__)


def _query_int(value: object) -> object:
    """Turn a query-string integer into an int before a literal check."""

    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value)
    return value


sme_router = APIRouter(
    prefix="/api/v1/sme",
    tags=["sme-business-intelligence"],
)

infer_router = APIRouter(
    prefix="/api/v1/internal/ml",
    tags=["internal-ml"],
    dependencies=[Depends(require_ingestion_key)],
)


@sme_router.get(
    "/organizations/{organization_id}/products/{product_id}/inventory-advice",
    response_model=SmartInventoryResponse,
)
def read_inventory_advice(
    organization_id: Annotated[int, Path(ge=1)],
    product_id: Annotated[int, Path(ge=1)],
    lead_time_days: Annotated[float, Query(ge=0, le=365)],
    current_user: User = Depends(sme_only),
    database_session: Session = Depends(get_db),
    service_level: Annotated[float, Query(gt=0, lt=1)] = 0.95,
    planning_days: Annotated[int, Query(ge=0, le=90)] = 7,
    on_order: Annotated[float, Query(ge=0)] = 0,
    horizon_days: Annotated[
        Literal[7, 14, 30],
        BeforeValidator(_query_int),
        Query(),
    ] = 30,
    current_stock: Annotated[float | None, Query(ge=0)] = None,
    gap_policy: Annotated[
        Literal["zero_inside_own_window", "observed_days_only"],
        Query(),
    ] = "zero_inside_own_window",
) -> SmartInventoryResponse:
    """Recommend stock for a product in an organization this SME can access."""

    try:
        result = advise_for_organization(
            database_session,
            user_id=current_user.id,
            organization_id=organization_id,
            product_id=product_id,
            lead_time_days=lead_time_days,
            current_stock=current_stock,
            service_level=service_level,
            planning_days=planning_days,
            on_order=on_order,
            horizon_days=horizon_days,
            gap_policy=gap_policy,
        )
    except InventoryServiceError as error:
        logger.info("Inventory advice rejected the request: %s", error)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    return SmartInventoryResponse.model_validate(result)


@infer_router.post(
    "/inventory/infer",
    response_model=SmartInventoryResponse,
)
def infer_inventory(payload: InventoryInferRequest) -> SmartInventoryResponse:
    """Calculate from the request. The result is not stored."""

    try:
        result = advise_inventory(
            payload.business_product_id,
            sales=[item.model_dump() for item in payload.sales] or None,
            daily_demand=[item.model_dump() for item in payload.daily_demand] or None,
            trained_product_id=payload.trained_product_id,
            current_stock=payload.current_stock,
            lead_time_days=payload.lead_time_days,
            service_level=payload.service_level,
            planning_days=payload.planning_days,
            on_order=payload.on_order,
            horizon_days=payload.horizon_days,
            forecast_method=payload.forecast_method,
            gap_policy=payload.gap_policy,
        )
    except InventoryServiceError as error:
        logger.info("Inventory advice rejected the request: %s", error)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    return SmartInventoryResponse.model_validate(result)
