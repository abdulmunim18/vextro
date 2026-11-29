"""Internal inference route for review sentiment and summarization."""

import logging

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies.ingestion import require_ingestion_key
from app.schemas.review_nlp import ReviewNlpRequest, ReviewNlpResponse
from app.services.review_nlp_service import ReviewNlpError, analyze_with_saved_models

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/internal/ml",
    tags=["internal-ml"],
    dependencies=[Depends(require_ingestion_key)],
)


@router.post(
    "/review-insights/infer",
    response_model=ReviewNlpResponse,
)
def infer_review_insights(payload: ReviewNlpRequest) -> ReviewNlpResponse:
    """Analyze the supplied reviews. This does not publish or store them."""

    try:
        result = analyze_with_saved_models(payload.product_id, payload.reviews)
    except ReviewNlpError as error:
        logger.info("Review insight inference rejected the request: %s", error)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    return ReviewNlpResponse.model_validate(result)
