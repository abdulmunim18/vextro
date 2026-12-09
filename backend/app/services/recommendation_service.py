"""Call the personalization ranker for an authenticated account or a supplied catalog.

The ranker lives in the machine-learning package. This module loads the
existing catalog and the recorded shopping actions. It does not change
accounts or roles.
"""

import sys
from pathlib import Path

from sqlalchemy.orm import Session

from app.repositories.recommendation_repository import (
    list_recommendation_catalog,
    list_recorded_interactions,
)
from app.schemas.recommendations import RecommendationQuery

ML_ROOT = Path(__file__).resolve().parents[3] / "ml"
if str(ML_ROOT) not in sys.path:
    sys.path.insert(0, str(ML_ROOT))

from personalization.prepare import PersonalizationDataError
from personalization.service import recommend_from_records

__all__ = [
    "PersonalizationDataError",
    "rank_candidates",
    "recommend_for_account",
    "recommend_from_records",
]


def rank_candidates(
    user_id: int,
    database_session: Session,
    product_ids: list[int],
    *,
    search_terms: list[str],
) -> list[int]:
    """Order products a caller already filtered, with the same ranker.

    The shopping assistant applies hard limits itself (budget, RAM, brand,
    stock) and asks this ranker only for the order, so a request ranks the
    same way in the chat and on the Recommendations page. Products the
    ranker does not return keep their place after the ranked ones.
    """

    unique_ids = list(dict.fromkeys(product_ids))
    if len(unique_ids) < 2:
        return unique_ids
    result = recommend_from_records(
        user_id,
        list_recommendation_catalog(database_session, unique_ids),
        list_recorded_interactions(database_session),
        search_terms=search_terms,
        limit=min(20, len(unique_ids)),
    )
    allowed = set(unique_ids)
    ranked = [
        int(product_id)
        for product_id in result["product_ids"]
        if str(product_id).isdigit() and int(product_id) in allowed
    ]
    return ranked + [product_id for product_id in unique_ids if product_id not in ranked]


def recommend_for_account(
    user_id: int,
    database_session: Session,
    query: RecommendationQuery,
) -> dict[str, object]:
    """Recommend from the live catalog for the authenticated user id."""

    recorded = list_recorded_interactions(database_session)
    searches = [
        row for row in recorded
        if row.get("interaction_type") == "search" and row.get("user_id") == user_id
    ]
    actions = [row for row in recorded if row.get("interaction_type") != "search"]
    return recommend_from_records(
        user_id,
        list_recommendation_catalog(database_session),
        actions,
        search_history=searches,
        include_strategy=True,
        categories=query.categories,
        brands=query.brands,
        budget_min=query.budget_min,
        budget_max=query.budget_max,
        search_terms=query.search_terms,
        limit=query.limit,
    )
