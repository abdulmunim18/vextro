"""Request and response contracts for review NLP inference.

The call analyzes the reviews in the request. It does not read or write
the review tables, and it does not replace review-risk analysis.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SentimentLabel = Literal["positive", "negative", "neutral", "mixed"]
AspectLabel = Literal["positive", "negative", "neutral", "mixed", "not_mentioned"]


class ReviewNlpRequest(BaseModel):
    """Reviews for one caller-supplied product id."""

    model_config = ConfigDict(extra="forbid")

    product_id: int = Field(ge=1)
    reviews: list[str] = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def reviews_are_bounded_strings(self) -> "ReviewNlpRequest":
        for index, review in enumerate(self.reviews, start=1):
            if len(review) > 10_000:
                raise ValueError(f"Review {index} exceeds 10000 characters.")
        return self


class SentimentPercentages(BaseModel):
    """Integer shares of the predicted labels. The three values sum to 100."""

    positive: int = Field(ge=0, le=100)
    negative: int = Field(ge=0, le=100)
    neutral: int = Field(ge=0, le=100)

    @model_validator(mode="after")
    def shares_sum_to_100(self) -> "SentimentPercentages":
        total = self.positive + self.negative + self.neutral
        if total != 100:
            raise ValueError(
                "positive, negative, and neutral percentages must sum to 100."
            )
        return self


class AspectSentiments(BaseModel):
    """One label per target aspect. not_mentioned means the reviews do not discuss it."""

    quality: AspectLabel
    shipping: AspectLabel
    durability: AspectLabel


class AspectDetail(BaseModel):
    sentiment: AspectLabel
    support: int = Field(ge=0)
    confidence: float | None = None
    counts: dict[str, int]
    evidence: list[str]


class SummaryPoints(BaseModel):
    """Verbatim points and repeated complaint clauses from these reviews."""

    model_config = ConfigDict(extra="ignore")

    key_positive_points: list[str]
    key_negative_points: list[str]
    quality_complaints: list[dict[str, Any]]
    shipping_complaints: list[dict[str, Any]]
    durability_complaints: list[dict[str, Any]]


class ReviewNlpResponse(BaseModel):
    """Product-level sentiment, aspect labels, and summary."""

    product_id: int = Field(ge=1)
    overall_sentiment: SentimentLabel
    overall_sentiment_rule: str
    percentages: SentimentPercentages
    prediction_counts: dict[str, int]
    aspects: AspectSentiments
    aspects_detail: dict[str, AspectDetail]
    summary: str
    summary_source: Literal["abstractive", "extractive"]
    extractive_summary: str
    abstractive_summary: str | None = None
    summary_points: SummaryPoints
    review_count: int = Field(ge=1)
    limitations: list[str]
    models: dict[str, Any] | None = None


class ProductReviewInsightResponse(BaseModel):
    """Stored-review analysis for the product page."""

    model_config = ConfigDict(extra="forbid")

    product_id: int = Field(ge=1)
    status: Literal["available", "no_reviews", "model_unavailable"]
    review_count: int = Field(ge=0)
    message: str
    insight: ReviewNlpResponse | None = None
