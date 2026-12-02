"""Backend access to the trained fake-review text classifier in ml/trust_verification.

If the model files or the ML packages are missing, every call returns None
and review-risk scoring continues with its rule signals only.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
from pathlib import Path
import sys

logger = logging.getLogger(__name__)

ML_ROOT = Path(__file__).resolve().parents[3] / "ml"


@dataclass(frozen=True)
class TextModelScores:
    probabilities: list[float | None]
    threshold: float
    model_version: str


def score_texts(texts: list[str | None]) -> TextModelScores | None:
    """Score review texts with the trained classifier, or None when unavailable."""

    if not texts:
        return None
    try:
        if str(ML_ROOT) not in sys.path:
            sys.path.insert(0, str(ML_ROOT))
        from trust_verification.classifier import model_info, text_fake_probabilities

        info = model_info()
        probabilities = text_fake_probabilities(texts)
    except Exception:  # A broken model must never stop review ingestion.
        logger.exception("Fake-review text model failed; using rule signals only.")
        return None
    if info is None or probabilities is None:
        return None
    return TextModelScores(
        probabilities=probabilities,
        threshold=float(info["threshold"]),
        model_version=str(info["model_version"]),
    )
