"""Store Trust Index responses (a VEXTRO estimate, not the store's rating)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class StoreTrustEvidence(BaseModel):
    rating_count: int = Field(ge=0)
    rated_listings: int = Field(ge=0)
    analyzed_reviews: int = Field(ge=0)
    flagged_reviews: int = Field(ge=0)
    available_listings: int = Field(ge=0)
    fresh_listings: int = Field(ge=0)
    last_checked_at: datetime | None


class StoreTrustResponse(BaseModel):
    platform_code: str
    platform_name: str
    label: Literal["VEXTRO estimate"] = "VEXTRO estimate"
    analysis_version: str
    trust_score: int | None = Field(default=None, ge=0, le=100)
    trust_level: Literal["high", "moderate", "low", "insufficient_data"]
    bayesian_rating: float | None
    components: dict[str, int]
    evidence: StoreTrustEvidence
    reasons: list[str]


class StoreTrustListResponse(BaseModel):
    analysis_version: str
    prior_mean_rating: float | None
    calculated_at: datetime
    stores: list[StoreTrustResponse]
