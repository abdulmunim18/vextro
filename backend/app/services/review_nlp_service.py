"""Let the FastAPI app call the module 6.5 review models.

Review ingestion, review-risk scoring, and the public product routes stay
as they are. This module only runs inference on reviews supplied in the
request. It does not open a review table.
"""

import sys
from pathlib import Path

from sqlalchemy.orm import Session

from app.repositories.review_repository import ReviewRepository

ML_ROOT = Path(__file__).resolve().parents[3] / "ml"
if str(ML_ROOT) not in sys.path:
    sys.path.insert(0, str(ML_ROOT))

from sentiment.service import ReviewNlpError

__all__ = [
    "ReviewNlpError",
    "analyze_stored_product_reviews",
    "analyze_with_saved_models",
]

_MAX_STORED_REVIEWS = 1000


def analyze_with_saved_models(product_id: int, reviews: list[str]) -> dict[str, object]:
    """Run the saved review models. The neural packages load on this call."""

    try:
        from sentiment.models import analyze_with_saved_models as analyze
    except ImportError as error:
        raise ReviewNlpError(
            "The sentiment packages are not installed, so reviews cannot be analyzed yet."
        ) from error
    return analyze(product_id, reviews)


def analyze_stored_product_reviews(
    database_session: Session,
    product_id: int,
) -> dict[str, object]:
    """Analyze review text already stored for one catalog product."""

    repository = ReviewRepository()
    if repository.get_product(database_session, product_id) is None:
        return {
            "product_id": product_id,
            "status": "not_found",
            "review_count": 0,
            "message": "Product not found.",
            "insight": None,
        }
    texts = repository.list_review_texts(
        database_session,
        product_id=product_id,
        limit=_MAX_STORED_REVIEWS,
    )
    if not texts:
        return {
            "product_id": product_id,
            "status": "no_reviews",
            "review_count": 0,
            "message": "This product has no stored review text to analyze.",
            "insight": None,
        }
    try:
        insight = analyze_with_saved_models(product_id, texts)
    except ReviewNlpError as error:
        message = str(error)
        unavailable = (
            "not installed" in message.lower()
            or "not found" in message.lower()
        )
        if unavailable:
            return {
                "product_id": product_id,
                "status": "model_unavailable",
                "review_count": len(texts),
                "message": message,
                "insight": None,
            }
        raise
    return {
        "product_id": product_id,
        "status": "available",
        "review_count": len(texts),
        "message": "Sentiment, aspects, and the summary were calculated from the stored reviews.",
        "insight": insight,
    }
