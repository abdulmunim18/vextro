"""Transactional orchestration of review-risk analysis and API aggregates."""

from math import ceil

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.product_listing import ProductListing
from app.models.raw_review import RawReview
from app.models.review_analysis import ReviewAnalysis
from app.repositories.review_analysis_repository import ReviewAnalysisRepository
from app.repositories.review_repository import ReviewRepository
from app.schemas.review_analysis import ProductReviewAnalysisResponse, ReviewAnalysisResponse
from app.services.review_risk_engine import VERSION, analyze_review
from app.services.review_text_model import TextModelScores, score_texts


class ReviewAnalysisService:
    def __init__(self) -> None:
        self.repository = ReviewAnalysisRepository()

    # Replaced in tests so scores do not depend on a local model file.
    score_texts = staticmethod(score_texts)

    def _analyze(self, session: Session, reviews: list[RawReview], peers: list[RawReview]) -> None:
        scores: TextModelScores | None = self.score_texts([review.review_text for review in reviews])
        history = self.repository.reviewer_history(session, reviews)
        titles: dict[int, str | None] = {}
        for index, review in enumerate(reviews):
            if review.product_listing_id not in titles:
                listing = session.get(ProductListing, review.product_listing_id)
                titles[review.product_listing_id] = listing.title if listing else None
            self.repository.upsert(
                session,
                review.id,
                analyze_review(
                    review,
                    peers,
                    text_probability=scores.probabilities[index] if scores else None,
                    text_threshold=scores.threshold if scores else None,
                    text_model_version=scores.model_version if scores else None,
                    reviewer_history=history.get(review.reviewer_external_id or "", []),
                    listing_title=titles[review.product_listing_id],
                ),
            )

    def analyze_listing(self, session: Session, listing_id: int) -> int:
        reviews = self.repository.listing_reviews(session, listing_id)
        self._analyze(session, reviews, reviews)
        return len(reviews)

    def analyze_one(self, session: Session, review_id: int) -> ReviewAnalysis:
        review = session.get(RawReview, review_id)
        if review is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review not found")
        peers = self.repository.listing_reviews(session, review.product_listing_id)
        self._analyze(session, [review], peers)
        session.flush()
        result = self.repository.review_result(session, review_id, VERSION)
        assert result is not None
        return result

    @staticmethod
    def as_response(review: RawReview, analysis: ReviewAnalysis) -> ReviewAnalysisResponse:
        return ReviewAnalysisResponse(
            review_id=review.id, listing_id=review.product_listing_id,
            analysis_version=analysis.analysis_version,
            suspicion_score=analysis.suspicion_score, suspicion_level=analysis.suspicion_level,
            duplicate_similarity_score=analysis.duplicate_similarity_score,
            text_anomaly_score=analysis.text_anomaly_score,
            rating_anomaly_score=analysis.rating_anomaly_score,
            temporal_anomaly_score=analysis.temporal_anomaly_score,
            reviewer_anomaly_score=analysis.reviewer_anomaly_score,
            is_exact_duplicate=analysis.is_exact_duplicate, is_near_duplicate=analysis.is_near_duplicate,
            signals=analysis.signals, reasons=analysis.reasons, analyzed_at=analysis.analyzed_at,
        )

    def product_summary(
        self, session: Session, *, product_id: int, listing_id: int | None, page: int, page_size: int,
        platform_code: str | None = None,
    ) -> ProductReviewAnalysisResponse:
        review_repository = ReviewRepository()
        if review_repository.get_product(session, product_id) is None:
            raise HTTPException(status_code=404, detail="Product not found")
        if listing_id is not None and not review_repository.listing_belongs_to_product(session, listing_id=listing_id, product_id=product_id):
            raise HTTPException(status_code=404, detail="Listing not found for this product")
        rows = self.repository.product_rows(session, product_id, listing_id, VERSION, platform_code)
        analyzed = [(review, result) for review, result in rows if result is not None]
        counts = {level: sum(result.suspicion_level == level for _, result in analyzed) for level in ("low", "medium", "high")}
        total = len(analyzed)
        return ProductReviewAnalysisResponse(
            product_id=product_id, listing_id=listing_id, analysis_version=VERSION,
            total_reviews=len(rows), analyzed_reviews=total,
            low=counts["low"], medium=counts["medium"], high=counts["high"],
            high_suspicion_percentage=round(counts["high"] * 100 / total, 2) if total else 0,
            average_suspicion_score=round(sum(result.suspicion_score for _, result in analyzed) / total, 2) if total else None,
            exact_duplicate_count=sum(result.is_exact_duplicate for _, result in analyzed),
            near_duplicate_count=sum(result.is_near_duplicate for _, result in analyzed),
            page=page, page_size=page_size, total_pages=ceil(total / page_size) if total else 0,
            reviews=[self.as_response(review, result) for review, result in analyzed[(page - 1) * page_size:page * page_size]],
        )

    def product_review_result(self, session: Session, *, product_id: int, review_id: int) -> ReviewAnalysisResponse:
        review = self.repository.product_review(session, product_id, review_id)
        if review is None:
            raise HTTPException(status_code=404, detail="Review not found for this product")
        result = self.repository.review_result(session, review_id, VERSION)
        if result is None:
            raise HTTPException(status_code=404, detail="Analysis not found; run review analysis for this listing")
        return self.as_response(review, result)
