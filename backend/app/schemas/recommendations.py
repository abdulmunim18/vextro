"""Request and response contracts for personalized recommendations.

The models live with the ranker so the API and the tests share one schema.
"""

import sys
from pathlib import Path

ML_ROOT = Path(__file__).resolve().parents[3] / "ml"
if str(ML_ROOT) not in sys.path:
    sys.path.insert(0, str(ML_ROOT))

from personalization.contracts import (
    RecommendationInferRequest,
    RecommendationQuery,
    RecommendationResponse,
)

__all__ = [
    "RecommendationInferRequest",
    "RecommendationQuery",
    "RecommendationResponse",
]
