"""Let the FastAPI app call the module 6.5 review models.

Review ingestion, review-risk scoring, and the public product routes stay
as they are. Stored-review analysis is calculated on request and kept in
memory until the reviews or the model files change; nothing is written to
the database.
"""

import copy
import hashlib
import sys
import threading
import time
from collections import OrderedDict
from pathlib import Path

from sqlalchemy.orm import Session

from app.repositories.review_repository import ReviewRepository

ML_ROOT = Path(__file__).resolve().parents[3] / "ml"
if str(ML_ROOT) not in sys.path:
    sys.path.insert(0, str(ML_ROOT))

from sentiment.service import MAX_REVIEW_CHARACTERS, ReviewNlpError, clean_review_text

__all__ = [
    "ReviewNlpError",
    "analyze_stored_product_reviews",
    "analyze_with_saved_models",
]

_MAX_STORED_REVIEWS = 1000
_CACHE_SIZE = 64
_RETRY_SUMMARY_SECONDS = 15 * 60
_CACHE: "OrderedDict[tuple[object, ...], tuple[dict[str, object], float | None]]" = OrderedDict()
_CACHE_LOCK = threading.Lock()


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
    stored = repository.list_review_texts(
        database_session,
        product_id=product_id,
        limit=_MAX_STORED_REVIEWS,
    )
    # One review that is only markup, or longer than the models accept, must
    # not break the whole page.
    texts = [text[:MAX_REVIEW_CHARACTERS] for text in stored if clean_review_text(text)]
    if not texts:
        return {
            "product_id": product_id,
            "status": "no_reviews",
            "review_count": 0,
            "message": "This product has no stored review text to analyze.",
            "insight": None,
        }
    try:
        insight = _cached_analysis(product_id, texts)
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


def _cached_analysis(product_id: int, texts: list[str]) -> dict[str, object]:
    """Reuse the last analysis of the same reviews with the same model files."""

    try:
        from sentiment.classifier import fingerprint
    except ImportError:
        return analyze_with_saved_models(product_id, texts)
    digest = hashlib.sha256("\x1e".join(texts).encode("utf-8")).hexdigest()
    key = (product_id, digest, fingerprint())
    with _CACHE_LOCK:
        found = _CACHE.get(key)
        if found is not None and (found[1] is None or time.monotonic() < found[1]):
            _CACHE.move_to_end(key)
            return copy.deepcopy(found[0])
    insight = analyze_with_saved_models(product_id, texts)
    summarizer = (insight.get("models") or {}).get("summarizer") or {}
    # Without the summarizer the result is kept for a while only, so installing
    # it takes effect; classifying every review again on each visit is too slow.
    expires = time.monotonic() + _RETRY_SUMMARY_SECONDS if summarizer.get("available") is False else None
    with _CACHE_LOCK:
        _CACHE[key] = (copy.deepcopy(insight), expires)
        _CACHE.move_to_end(key)
        while len(_CACHE) > _CACHE_SIZE:
            _CACHE.popitem(last=False)
    return insight
