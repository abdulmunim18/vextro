"""Transactional ingestion and retrieval for marketplace reviews."""

from math import ceil

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.repositories.review_repository import ReviewRepository
from app.schemas.reviews import (
    ProductReviewsResponse,
    ReviewBatchInput,
    ReviewBatchResponse,
    ReviewIngestionItemResponse,
    ReviewResponse,
)
from app.services.review_normalization import build_review_fingerprint
from app.services.review_analysis_service import ReviewAnalysisService
from app.services.seller_trust_service import SellerTrustService


class ReviewService:
    def __init__(self, repository: ReviewRepository | None = None) -> None:
        self.repository = repository or ReviewRepository()

    def ingest_batch(
        self,
        database_session: Session,
        payload: ReviewBatchInput,
    ) -> ReviewBatchResponse:
        listing = self.repository.get_listing(
            database_session,
            platform_code=payload.platform_code,
            external_listing_id=payload.external_listing_id,
        )
        if listing is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=(
                    "No active marketplace listing matches the supplied "
                    "platform and external listing ID."
                ),
            )

        results: list[ReviewIngestionItemResponse] = []
        created_count = 0
        corrected_count = 0
        try:
            for item in payload.reviews:
                fingerprint = build_review_fingerprint(
                    platform_code=payload.platform_code,
                    listing_external_id=payload.external_listing_id,
                    external_review_id=item.external_review_id,
                    reviewer_external_id=item.reviewer_external_id,
                    reviewer_display_name=item.reviewer_display_name,
                    rating=item.rating,
                    review_text=item.review_text,
                    reviewed_at=(
                        item.reviewed_at
                        if hasattr(item.reviewed_at, "isoformat")
                        else None
                    ),
                )
                corrected = self._correct_misread_rating(
                    database_session, payload, listing, item, fingerprint
                )
                if corrected is not None:
                    corrected_count += 1
                    results.append(
                        ReviewIngestionItemResponse(
                            id=corrected.id,
                            status="duplicate",
                            external_review_id=corrected.external_review_id,
                            review_fingerprint=corrected.review_fingerprint,
                        )
                    )
                    continue
                shifted = (
                    self.repository.find_date_shifted_review(
                        database_session,
                        listing_id=listing.id,
                        reviewer_display_name=item.reviewer_display_name,
                        rating=item.rating,
                        review_text=item.review_text,
                        reviewed_at=item.reviewed_at,
                    )
                    if item.external_review_id is None
                    and item.reviewer_display_name
                    and hasattr(item.reviewed_at, "isoformat")
                    else None
                )
                if shifted is not None:
                    results.append(
                        ReviewIngestionItemResponse(
                            id=shifted.id,
                            status="duplicate",
                            external_review_id=shifted.external_review_id,
                            review_fingerprint=shifted.review_fingerprint,
                        )
                    )
                    continue
                review, created = self.repository.insert_review(
                    database_session,
                    values={
                        "platform_id": listing.platform_id,
                        "product_listing_id": listing.id,
                        "seller_id": listing.seller_id,
                        "external_review_id": item.external_review_id,
                        "review_fingerprint": fingerprint,
                        "reviewer_external_id": item.reviewer_external_id,
                        "reviewer_display_name": item.reviewer_display_name,
                        "rating": item.rating,
                        "review_text": item.review_text,
                        "reviewed_at": item.reviewed_at,
                        "verified_purchase": item.verified_purchase,
                        "helpful_count": item.helpful_count,
                        "source_url": str(payload.source_url),
                        "raw_metadata": item.raw_metadata,
                    },
                )
                created_count += int(created)
                results.append(
                    ReviewIngestionItemResponse(
                        id=review.id,
                        status="created" if created else "duplicate",
                        external_review_id=review.external_review_id,
                        review_fingerprint=review.review_fingerprint,
                    )
                )
            # Keep derived evidence and its source reviews in one transaction.
            if created_count or corrected_count:
                self.repository.refresh_listing_aggregate(
                    database_session,
                    listing_id=listing.id,
                )
                ReviewAnalysisService().analyze_listing(database_session, listing.id)
                if listing.seller_id is not None:
                    SellerTrustService().recalculate(database_session, listing.seller_id)
            database_session.commit()
        except HTTPException:
            database_session.rollback()
            raise
        except Exception:
            database_session.rollback()
            raise

        return ReviewBatchResponse(
            platform_code=payload.platform_code,
            listing_id=listing.id,
            seller_id=listing.seller_id,
            created_count=created_count,
            duplicate_count=len(results) - created_count,
            items=results,
        )

    def _correct_misread_rating(self, database_session, payload, listing, item, fingerprint):
        """Fix a stored review whose rating an older parser misread.

        Only for items whose source marks the rating as reliable
        (``raw_metadata.rating_source``). The stored row keeps its id, so its
        history and analyses stay linked; rating, fingerprint and metadata
        take the new values. Returns the corrected row, or None.
        """

        if (
            item.external_review_id is not None
            or not (item.raw_metadata or {}).get("rating_source")
            or not hasattr(item.reviewed_at, "isoformat")
        ):
            return None
        stored = self.repository.find_review_with_unchecked_rating(
            database_session,
            listing_id=listing.id,
            reviewer_display_name=item.reviewer_display_name,
            review_text=item.review_text,
            reviewed_at=item.reviewed_at,
        )
        if stored is None:
            return None
        metadata = {**(stored.raw_metadata or {}), **(item.raw_metadata or {})}
        if stored.rating != item.rating:
            metadata["rating_corrected_from"] = stored.rating
        clash = self.repository.find_by_fingerprint(
            database_session, platform_id=listing.platform_id, fingerprint=fingerprint
        )
        if clash is not None and clash.id != stored.id:
            # The review is already stored correctly: drop the misread copy.
            database_session.delete(stored)
            database_session.flush()
            return clash
        stored.rating = item.rating
        stored.review_fingerprint = fingerprint
        stored.reviewed_at = item.reviewed_at
        stored.raw_metadata = metadata
        database_session.flush()
        return stored

    def get_product_reviews(
        self,
        database_session: Session,
        *,
        product_id: int,
        listing_id: int | None,
        page: int,
        page_size: int,
        platform_code: str | None = None,
    ) -> ProductReviewsResponse:
        if self.repository.get_product(database_session, product_id) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product not found",
            )
        if listing_id is not None and not self.repository.listing_belongs_to_product(
            database_session,
            listing_id=listing_id,
            product_id=product_id,
        ):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Listing not found for this product",
            )

        rows, total = self.repository.list_product_reviews(
            database_session,
            product_id=product_id,
            listing_id=listing_id,
            offset=(page - 1) * page_size,
            limit=page_size,
            platform_code=platform_code,
        )
        average, distribution = self.repository.get_product_rating_aggregates(
            database_session,
            product_id=product_id,
            listing_id=listing_id,
            platform_code=platform_code,
        )
        items = [
            ReviewResponse(
                id=review.id,
                platform_code=platform_code,
                product_listing_id=review.product_listing_id,
                seller_id=review.seller_id,
                external_review_id=review.external_review_id,
                review_fingerprint=review.review_fingerprint,
                reviewer_external_id=review.reviewer_external_id,
                reviewer_display_name=review.reviewer_display_name,
                rating=review.rating,
                review_text=review.review_text,
                reviewed_at=review.reviewed_at,
                verified_purchase=review.verified_purchase,
                helpful_count=review.helpful_count,
                source_url=review.source_url,
                raw_metadata=review.raw_metadata,
                created_at=review.created_at,
                updated_at=review.updated_at,
            )
            for review, platform_code in rows
        ]
        return ProductReviewsResponse(
            product_id=product_id,
            listing_id=listing_id,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=ceil(total / page_size) if total else 0,
            average_rating=average,
            rating_distribution=distribution,
            items=items,
        )
