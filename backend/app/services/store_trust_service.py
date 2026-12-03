"""Collect each store's evidence and score it with store_trust_engine."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import Integer, and_, case, func, select
from sqlalchemy.orm import Session

from app.models.platform import Platform
from app.models.product_listing import ProductListing
from app.models.raw_review import RawReview
from app.models.review_analysis import ReviewAnalysis
from app.schemas.store_trust import StoreTrustEvidence, StoreTrustListResponse, StoreTrustResponse
from app.services.review_risk_engine import VERSION as REVIEW_RISK_VERSION
from app.services.store_trust_engine import FRESH_DAYS, VERSION, StoreEvidence, score_store


class StoreTrustService:
    def stores(self, session: Session) -> StoreTrustListResponse:
        now = datetime.now(UTC)
        rated = and_(ProductListing.review_count > 0, ProductListing.rating.is_not(None))
        listing_rows = session.execute(
            select(
                Platform.code,
                Platform.name,
                func.coalesce(func.sum(case((rated, ProductListing.rating * ProductListing.review_count))), 0),
                func.coalesce(func.sum(case((rated, ProductListing.review_count))), 0),
                func.count(case((rated, ProductListing.id))),
                func.count(case((ProductListing.is_available.is_(True), ProductListing.id))),
                func.count(
                    case(
                        (
                            and_(
                                ProductListing.is_available.is_(True),
                                ProductListing.last_seen_at >= now - timedelta(days=FRESH_DAYS),
                            ),
                            ProductListing.id,
                        )
                    )
                ),
                func.max(ProductListing.last_seen_at),
            )
            .outerjoin(ProductListing, ProductListing.platform_id == Platform.id)
            .where(Platform.is_active.is_(True))
            .group_by(Platform.code, Platform.name)
            .order_by(Platform.name)
        ).all()
        review_rows = dict(
            (code, (analyzed, flagged))
            for code, analyzed, flagged in session.execute(
                select(
                    Platform.code,
                    func.count(ReviewAnalysis.id),
                    func.sum(func.cast(ReviewAnalysis.suspicion_level != "low", Integer)),
                )
                .join(RawReview, RawReview.platform_id == Platform.id)
                .join(
                    ReviewAnalysis,
                    and_(
                        ReviewAnalysis.raw_review_id == RawReview.id,
                        ReviewAnalysis.analysis_version == REVIEW_RISK_VERSION,
                    ),
                )
                .group_by(Platform.code)
            ).all()
        )

        total_sum = sum(float(row[2]) for row in listing_rows)
        total_count = sum(int(row[3]) for row in listing_rows)
        prior_mean = total_sum / total_count if total_count else None

        stores = []
        for code, name, rating_sum, rating_count, rated_listings, available, fresh, last_seen in listing_rows:
            analyzed, flagged = review_rows.get(code, (0, 0))
            evidence = StoreEvidence(
                rating_sum=float(rating_sum),
                rating_count=int(rating_count),
                analyzed_reviews=int(analyzed),
                flagged_reviews=int(flagged or 0),
                available_listings=int(available),
                fresh_listings=int(fresh),
            )
            result = score_store(evidence, prior_mean if prior_mean is not None else 0.0)
            stores.append(
                StoreTrustResponse(
                    platform_code=code,
                    platform_name=name,
                    analysis_version=VERSION,
                    trust_score=result.trust_score,
                    trust_level=result.trust_level,
                    bayesian_rating=result.bayesian_rating,
                    components=result.components,
                    evidence=StoreTrustEvidence(
                        rating_count=evidence.rating_count,
                        rated_listings=int(rated_listings),
                        analyzed_reviews=evidence.analyzed_reviews,
                        flagged_reviews=evidence.flagged_reviews,
                        available_listings=evidence.available_listings,
                        fresh_listings=evidence.fresh_listings,
                        last_checked_at=last_seen,
                    ),
                    reasons=result.reasons,
                )
            )

        return StoreTrustListResponse(
            analysis_version=VERSION,
            prior_mean_rating=round(prior_mean, 2) if prior_mean is not None else None,
            calculated_at=now,
            stores=stores,
        )
