"""Call the personalization ranker for an authenticated account or a supplied catalog.

The ranker lives in the machine-learning package. This module loads the
existing catalog and the recorded interactions. It does not change accounts
or roles.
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
    "recommend_for_account",
    "recommend_from_records",
]


def recommend_for_account(
    user_id: int,
    database_session: Session,
    query: RecommendationQuery,
) -> dict[str, object]:
    """Recommend from the live catalog for the authenticated user id."""

    return recommend_from_records(
        user_id,
        list_recommendation_catalog(database_session),
        list_recorded_interactions(database_session),
        categories=query.categories,
        brands=query.brands,
        budget_min=query.budget_min,
        budget_max=query.budget_max,
        search_terms=query.search_terms,
        limit=query.limit,
    )
