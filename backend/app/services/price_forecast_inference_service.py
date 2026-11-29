"""Let the FastAPI app call the saved price-forecast model.

The public forecast read and the publish route already exist. This module
only exposes inference. It does not open a second database table or replace
those routes.
"""

import sys
from pathlib import Path

ML_ROOT = Path(__file__).resolve().parents[3] / "ml"
if str(ML_ROOT) not in sys.path:
    sys.path.insert(0, str(ML_ROOT))

from price_forecasting.inference import (
    PriceForecastInferenceError,
    infer_price_forecast,
)

__all__ = [
    "PriceForecastInferenceError",
    "infer_price_forecast",
]
