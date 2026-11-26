"""Internal hand-off route for the independent ML forecasting module."""

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies.ingestion import require_ingestion_key
from app.core.database import get_db
from app.schemas.price_intelligence import (
    PriceForecastDecisionResponse,
    PriceForecastInferenceRequest,
    PriceForecastPublishRequest,
    ProductPriceForecastResponse,
)
from app.services.price_forecast_inference_service import (
    PriceForecastInferenceError,
    infer_price_forecast,
)
from app.services.price_intelligence_service import publish_price_forecast

logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/api/v1/internal/ml",
    tags=["internal-ml"],
    dependencies=[Depends(require_ingestion_key)],
)


@router.post(
    "/price-forecasts/infer",
    response_model=PriceForecastDecisionResponse,
)
def infer_price_forecast_endpoint(
    payload: PriceForecastInferenceRequest,
) -> PriceForecastDecisionResponse:
    """Forecast from supplied observations without writing a published forecast.

    The public read remains GET /api/v1/products/{product_id}/forecast.
    Publishing remains POST /api/v1/internal/ml/price-forecasts.
    """

    try:
        result = infer_price_forecast(
            payload.product_id,
            payload.observations,
            currency=payload.currency,
            horizon_days=payload.horizon_days,
        )
    except PriceForecastInferenceError as error:
        logger.info("Price forecast inference rejected the request: %s", error)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error

    return PriceForecastDecisionResponse.model_validate(result)


@router.post(
    "/price-forecasts",
    response_model=ProductPriceForecastResponse,
    status_code=status.HTTP_201_CREATED,
)
def publish_price_forecast_endpoint(
    payload: PriceForecastPublishRequest,
    database_session: Session = Depends(get_db),
) -> ProductPriceForecastResponse:
    """Publish a validated, metric-bearing forecast from the ML service."""

    try:
        result = publish_price_forecast(database_session, payload)
    except ValueError as error:
        logger.info("Price forecast publication rejected the request: %s", error)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error

    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active product variant not found",
        )

    return result
