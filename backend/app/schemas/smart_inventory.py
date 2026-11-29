"""Request and response contracts for smart inventory.

The models live with the demand service so the API and the tests share one schema.
"""

import sys
from pathlib import Path

ML_ROOT = Path(__file__).resolve().parents[3] / "ml"
if str(ML_ROOT) not in sys.path:
    sys.path.insert(0, str(ML_ROOT))

from demand_forecasting.contracts import (
    InventoryInferRequest,
    SmartInventoryResponse,
)

__all__ = [
    "InventoryInferRequest",
    "SmartInventoryResponse",
]
