"""Request and response contracts for the personalization service.

The response has the five fields the VEXTRO route returns, and the account
route also reports ``strategy``: behaviour, ratings, context, popular or
catalog. Only "behaviour" and "ratings" are personalised lists. Scores are the
ranker's scores. This module does not invent a ranking.

Age, gender, and location are not fields. VEXTRO does not store them for
recommendations, and this service does not infer them.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator, model_validator

MODEL_VERSION: Literal["hybrid_v1"] = "hybrid_v1"
INTERACTION_TYPES = (
    "view",
    "compare",
    "click",
    "review",
    "wishlist",
    "cart",
    "purchase",
    "verified_purchase",
)
InteractionType = Literal[
    "view",
    "compare",
    "click",
    "review",
    "wishlist",
    "cart",
    "purchase",
    "verified_purchase",
]
CollaborativeSource = Literal["fit_interactions", "saved_beauty"]


def _keep_identifier(value: object) -> object:
    """Keep an integer id as an integer and a string id as a string."""

    if isinstance(value, bool) or value is None:
        raise ValueError("An id must be an integer or a string.")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError("An id must be an integer or a string.")
        return text
    raise ValueError("An id must be an integer or a string.")


Identifier = Annotated[int | str, BeforeValidator(_keep_identifier)]


class CatalogProduct(BaseModel):
    """One product the ranker may consider. This is not a new catalog table."""

    model_config = ConfigDict(extra="forbid")

    product_id: Identifier
    product_name: str = Field(min_length=1, max_length=500)
    description: str | None = Field(default=None, max_length=8000)
    category: str | None = Field(default=None, max_length=200)
    brand: str | None = Field(default=None, max_length=200)
    specifications: str | dict[str, Any] | None = None
    price: float | None = Field(default=None, ge=0)
    is_active: bool = True
    is_available: bool = True

    @field_validator("product_name")
    @classmethod
    def name_is_present(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("product_name is required.")
        return text


class RatingEvent(BaseModel):
    """One supplied interaction. A rating is a whole number of stars."""

    model_config = ConfigDict(extra="forbid")

    user_id: Identifier
    product_id: Identifier
    rating: float | None = Field(default=None, ge=1, le=5)
    interaction_type: InteractionType = "review"
    timestamp: datetime | None = None

    @field_validator("rating")
    @classmethod
    def rating_is_a_whole_star(cls, value: float | None) -> float | None:
        if value is None:
            return None
        if abs(value - round(value)) > 1e-6:
            raise ValueError("rating must be a whole number from 1 to 5.")
        return float(int(round(value)))


class RecommendationQuery(BaseModel):
    """Context the caller states on this request. It is not read from the user row."""

    model_config = ConfigDict(extra="forbid")

    categories: list[str] = Field(default_factory=list, max_length=20)
    brands: list[str] = Field(default_factory=list, max_length=20)
    budget_min: float | None = Field(default=None, ge=0)
    budget_max: float | None = Field(default=None, ge=0)
    search_terms: list[str] = Field(default_factory=list, max_length=20)
    limit: int = Field(default=5, ge=1, le=20)

    @field_validator("categories", "brands", "search_terms")
    @classmethod
    def labels_are_short(cls, values: list[str]) -> list[str]:
        cleaned = []
        for value in values:
            text = value.strip()
            if not text:
                continue
            if len(text) > 200:
                raise ValueError("A category, brand, or search term is longer than 200 characters.")
            cleaned.append(text)
        return cleaned

    @model_validator(mode="after")
    def budget_is_ordered(self) -> "RecommendationQuery":
        if (
            self.budget_min is not None
            and self.budget_max is not None
            and self.budget_min > self.budget_max
        ):
            raise ValueError("budget_min cannot be greater than budget_max.")
        return self


class RecommendationInferRequest(RecommendationQuery):
    """A caller-supplied catalog and history. This request does not open the database."""

    user_id: Identifier
    products: list[CatalogProduct] = Field(min_length=1, max_length=5000)
    interactions: list[RatingEvent] = Field(default_factory=list, max_length=20000)
    collaborative_model: CollaborativeSource = "fit_interactions"


class RecommendationResponse(BaseModel):
    """Ranked product ids and the scores that produced that order."""

    model_config = ConfigDict(extra="forbid")

    user_id: Identifier
    product_ids: list[Identifier]
    scores: list[float]
    reason: str = Field(min_length=1)
    model_version: Literal["hybrid_v1", "behaviour_v1"]
    strategy: Literal["behaviour", "ratings", "context", "popular", "catalog"] | None = None

    @model_validator(mode="after")
    def scores_match_products(self) -> "RecommendationResponse":
        if len(self.product_ids) != len(self.scores):
            raise ValueError("product_ids and scores must have the same length.")
        return self
