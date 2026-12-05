"""Store Trust Index (``store-trust-v1``): a VEXTRO estimate per store.

It is not the store's own rating and not proof that a store is safe. It
combines three parts, each 0-100, documented in docs/store-trust-index.md:

- customer rating (weight 0.5): Bayesian average of the store's listing
  ratings, pulled towards the all-store mean by PRIOR_RATINGS ratings, so a
  few perfect ratings cannot beat a long record of good ones;
- review integrity (0.3): share of the store's analysed reviews that
  review-risk did not flag medium or high; needs MIN_ANALYZED_REVIEWS;
- data freshness (0.2): share of the store's available listings that VEXTRO
  checked in the last FRESH_DAYS days.

A store needs MIN_RATINGS ratings for a score; otherwise its level is
``insufficient_data``. A part without enough evidence is left out and the
weights of the others are rescaled; the response names the parts used.
"""

from __future__ import annotations

from dataclasses import dataclass, field

VERSION = "store-trust-v1"
PRIOR_RATINGS = 30
MIN_RATINGS = 30
MIN_ANALYZED_REVIEWS = 30
FRESH_DAYS = 7
WEIGHTS = {"customer_rating": 0.5, "review_integrity": 0.3, "data_freshness": 0.2}
HIGH = 80
MODERATE = 60


@dataclass(frozen=True)
class StoreEvidence:
    rating_sum: float  # sum of listing rating x listing rating count
    rating_count: int
    analyzed_reviews: int
    flagged_reviews: int  # medium or high review-risk
    available_listings: int
    fresh_listings: int


@dataclass
class StoreTrust:
    trust_score: int | None
    trust_level: str
    bayesian_rating: float | None
    components: dict[str, int] = field(default_factory=dict)
    reasons: list[str] = field(default_factory=list)


def bayesian_rating(evidence: StoreEvidence, prior_mean: float) -> float:
    return (PRIOR_RATINGS * prior_mean + evidence.rating_sum) / (PRIOR_RATINGS + evidence.rating_count)


def score_store(evidence: StoreEvidence, prior_mean: float) -> StoreTrust:
    if evidence.rating_count < MIN_RATINGS:
        return StoreTrust(
            trust_score=None,
            trust_level="insufficient_data",
            bayesian_rating=None,
            reasons=[
                f"Only {evidence.rating_count} customer ratings collected; "
                f"the index needs at least {MIN_RATINGS}."
            ],
        )

    rating = bayesian_rating(evidence, prior_mean)
    components = {"customer_rating": round((rating - 1) / 4 * 100)}
    reasons = [
        f"Customer rating {rating:.2f}/5 from {evidence.rating_count:,} ratings "
        f"(Bayesian average, {PRIOR_RATINGS} prior ratings at the all-store mean {prior_mean:.2f})."
    ]

    if evidence.analyzed_reviews >= MIN_ANALYZED_REVIEWS:
        clean_share = 1 - evidence.flagged_reviews / evidence.analyzed_reviews
        components["review_integrity"] = round(clean_share * 100)
        reasons.append(
            f"{evidence.flagged_reviews} of {evidence.analyzed_reviews:,} analysed reviews "
            "flagged medium or high by review-risk."
        )
    else:
        reasons.append(
            f"Review integrity left out: {evidence.analyzed_reviews} analysed reviews, "
            f"at least {MIN_ANALYZED_REVIEWS} needed."
        )

    if evidence.available_listings:
        components["data_freshness"] = round(evidence.fresh_listings / evidence.available_listings * 100)
        reasons.append(
            f"{evidence.fresh_listings:,} of {evidence.available_listings:,} available listings "
            f"checked in the last {FRESH_DAYS} days."
        )

    weight = sum(WEIGHTS[name] for name in components)
    score = round(sum(WEIGHTS[name] * value for name, value in components.items()) / weight)
    level = "high" if score >= HIGH else "moderate" if score >= MODERATE else "low"
    return StoreTrust(
        trust_score=score,
        trust_level=level,
        bayesian_rating=round(rating, 2),
        components=components,
        reasons=reasons,
    )
