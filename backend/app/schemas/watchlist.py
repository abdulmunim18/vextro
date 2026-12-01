from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.product_catalog import ProductListItemResponse


class WatchlistItemResponse(BaseModel):
    """One product saved by the authenticated consumer."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    canonical_product_id: int
    created_at: datetime
    product: ProductListItemResponse


class WatchlistResponse(BaseModel):
    """The authenticated consumer's complete product watchlist."""

    total: int = Field(ge=0)
    items: list[WatchlistItemResponse] = Field(default_factory=list)
