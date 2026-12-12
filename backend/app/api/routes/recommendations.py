"""Personalized recommendations for the authenticated consumer.

`GET /api/v1/recommendations` uses the access token's user id, the existing
catalog and recorded shopping actions. It does not accept a different user
id. `strategy` says whether the list is personalised.

`POST /api/v1/recommendations/events` records one action of the signed-in
consumer; `DELETE` on the same path erases that account's actions.

`POST /api/v1/internal/ml/recommendations/infer` ranks a catalog supplied in
the request. It uses the ingestion key and does not open the database.
"""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.dependencies.ingestion import require_ingestion_key
from app.api.dependencies.roles import consumer_only
from app.core.database import get_db
from app.models.user import User
from app.schemas.recommendations import (
    RecommendationInferRequest,
    RecommendationQuery,
    RecommendationResponse,
)
from app.schemas.user_events import ErasedEventsResponse, UserEventRequest, UserEventResponse
from app.services.recommendation_service import (
    PersonalizationDataError,
    recommend_for_account,
    recommend_from_records,
)
from app.services.user_event_service import ProductNotFoundError, erase_events, record_event

logger = logging.getLogger(__name__)

public_router = APIRouter(
    prefix="/api/v1",
    tags=["recommendations"],
)

infer_router = APIRouter(
    prefix="/api/v1/internal/ml",
    tags=["internal-ml"],
    dependencies=[Depends(require_ingestion_key)],
)


def recommendation_query(
    limit: Annotated[int, Query(ge=1, le=20)] = 5,
    category: Annotated[list[str] | None, Query()] = None,
    brand: Annotated[list[str] | None, Query()] = None,
    budget_min: Annotated[float | None, Query(ge=0)] = None,
    budget_max: Annotated[float | None, Query(ge=0)] = None,
    search: Annotated[str | None, Query(max_length=200)] = None,
) -> RecommendationQuery:
    """Read the stated context from the query string."""

    terms = [search.strip()] if search is not None and search.strip() else []
    try:
        return RecommendationQuery(
            categories=category or [],
            brands=brand or [],
            budget_min=budget_min,
            budget_max=budget_max,
            search_terms=terms,
            limit=limit,
        )
    except ValidationError as error:
        message = "Invalid recommendation query."
        if error.errors():
            message = str(error.errors()[0]["msg"])
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=message,
        ) from error


@public_router.get(
    "/recommendations",
    response_model=RecommendationResponse,
    response_model_exclude_none=True,
)
def read_recommendations(
    query: Annotated[RecommendationQuery, Depends(recommendation_query)],
    current_user: User = Depends(consumer_only),
    database_session: Session = Depends(get_db),
) -> RecommendationResponse:
    """Return recommendations for the authenticated consumer."""

    try:
        result = recommend_for_account(current_user.id, database_session, query)
    except PersonalizationDataError as error:
        logger.info("Recommendation request rejected: %s", error)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    return RecommendationResponse.model_validate(result)


@public_router.post(
    "/recommendations/events",
    response_model=UserEventResponse,
)
def record_user_event(
    payload: UserEventRequest,
    current_user: User = Depends(consumer_only),
    database_session: Session = Depends(get_db),
) -> UserEventResponse:
    """Record one action of the signed-in consumer."""

    try:
        recorded = record_event(
            database_session,
            user_id=current_user.id,
            event_type=payload.event_type,
            product_id=payload.product_id,
            search_query=payload.search_query,
        )
    except ProductNotFoundError as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    return UserEventResponse(recorded=recorded)


@public_router.delete(
    "/recommendations/events",
    response_model=ErasedEventsResponse,
)
def erase_user_events(
    current_user: User = Depends(consumer_only),
    database_session: Session = Depends(get_db),
) -> ErasedEventsResponse:
    """Forget the signed-in consumer's recorded actions."""

    return ErasedEventsResponse(deleted=erase_events(database_session, user_id=current_user.id))


@infer_router.post(
    "/recommendations/infer",
    response_model=RecommendationResponse,
    response_model_exclude_none=True,
)
def infer_recommendations(payload: RecommendationInferRequest) -> RecommendationResponse:
    """Rank the catalog in the request. The result is not stored."""

    try:
        result = recommend_from_records(
            payload.user_id,
            [product.model_dump() for product in payload.products],
            [interaction.model_dump() for interaction in payload.interactions],
            categories=payload.categories,
            brands=payload.brands,
            budget_min=payload.budget_min,
            budget_max=payload.budget_max,
            search_terms=payload.search_terms,
            limit=payload.limit,
            collaborative_model=payload.collaborative_model,
        )
    except PersonalizationDataError as error:
        logger.info("Recommendation request rejected: %s", error)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    return RecommendationResponse.model_validate(result)
