"""Database operations for normalized marketplace reviews."""

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload

from app.models.canonical_product import CanonicalProduct
from app.models.platform import Platform
from app.models.product_listing import ProductListing
from app.models.product_variant import ProductVariant
from app.models.raw_review import RawReview

# Largest gap seen between two crawls' dates for one PriceOye review
# (2 Dec 2026: 55 of 56 repeated reviews were 1-3 days apart).
DATE_SHIFT_DAYS = 3


def product_review_filters(product_id: int, listing_id: int | None, platform_code: str | None) -> list:
    """WHERE clauses for one product's reviews, optionally of one listing or one store.

    The caller joins ProductListing and ProductVariant. A store is matched by
    its code (``daraz``), so an unknown code simply finds no reviews.
    """

    filters = [ProductVariant.canonical_product_id == product_id]
    if listing_id is not None:
        filters.append(RawReview.product_listing_id == listing_id)
    if platform_code is not None:
        filters.append(
            RawReview.platform_id.in_(select(Platform.id).where(Platform.code == platform_code))
        )
    return filters


class ReviewRepository:
    @staticmethod
    def get_listing(
        database_session: Session,
        *,
        platform_code: str,
        external_listing_id: str,
    ) -> ProductListing | None:
        statement = (
            select(ProductListing)
            .join(Platform, Platform.id == ProductListing.platform_id)
            .options(selectinload(ProductListing.seller))
            .where(
                Platform.code == platform_code,
                Platform.is_active.is_(True),
                ProductListing.external_id == external_listing_id,
            )
        )
        return database_session.scalar(statement)

    @staticmethod
    def find_date_shifted_review(
        database_session: Session,
        *,
        listing_id: int,
        reviewer_display_name: str,
        rating: int,
        review_text: str | None,
        reviewed_at: datetime,
    ) -> RawReview | None:
        """Return the stored copy of a review whose shown date has moved.

        PriceOye shows the same review one to three days apart on different
        crawls. The fingerprint includes the date, so without this lookup the
        same review is stored again, and the copy then counts as copied text.
        """

        window = timedelta(days=DATE_SHIFT_DAYS)
        return database_session.scalar(
            select(RawReview)
            .where(
                RawReview.product_listing_id == listing_id,
                RawReview.external_review_id.is_(None),
                func.lower(RawReview.reviewer_display_name)
                == reviewer_display_name.lower(),
                RawReview.rating == rating,
                RawReview.review_text.is_not_distinct_from(review_text),
                RawReview.reviewed_at.between(reviewed_at - window, reviewed_at + window),
            )
            .order_by(RawReview.id)
            .limit(1)
        )

    @staticmethod
    def find_by_fingerprint(
        database_session: Session,
        *,
        platform_id: int,
        fingerprint: str,
    ) -> RawReview | None:
        return database_session.scalar(
            select(RawReview).where(
                RawReview.platform_id == platform_id,
                RawReview.review_fingerprint == fingerprint,
            )
        )

    @staticmethod
    def find_review_with_unchecked_rating(
        database_session: Session,
        *,
        listing_id: int,
        reviewer_display_name: str | None,
        review_text: str | None,
        reviewed_at: datetime,
    ) -> RawReview | None:
        """Return a stored copy of this review whose rating was misread.

        Until 3 Dec 2026 the PriceOye parser counted empty star images too,
        so it stored every review as 5 stars. Rows read by the fixed parser
        carry ``raw_metadata.rating_source``; a row without it, for the same
        reviewer and text within the date-shift window, is the same review
        with the wrong rating.
        """

        if reviewer_display_name is None and review_text is None:
            return None
        window = timedelta(days=DATE_SHIFT_DAYS)
        name_matches = (
            RawReview.reviewer_display_name.is_(None)
            if reviewer_display_name is None
            else func.lower(RawReview.reviewer_display_name) == reviewer_display_name.lower()
        )
        return database_session.scalar(
            select(RawReview)
            .where(
                RawReview.product_listing_id == listing_id,
                RawReview.external_review_id.is_(None),
                name_matches,
                RawReview.review_text.is_not_distinct_from(review_text),
                RawReview.reviewed_at.between(reviewed_at - window, reviewed_at + window),
                ~RawReview.raw_metadata.has_key("rating_source"),
            )
            .order_by(RawReview.id)
            .limit(1)
        )

    @staticmethod
    def insert_review(
        database_session: Session,
        *,
        values: dict[str, object],
    ) -> tuple[RawReview, bool]:
        statement = (
            insert(RawReview)
            .values(**values)
            .on_conflict_do_nothing()
            .returning(RawReview.id)
        )
        review_id = database_session.scalar(statement)
        created = review_id is not None

        if review_id is None:
            review_id = database_session.scalar(
                select(RawReview.id).where(
                    RawReview.platform_id == values["platform_id"],
                    RawReview.review_fingerprint
                    == values["review_fingerprint"],
                )
            )

        if review_id is None:
            external_review_id = values.get("external_review_id")
            if external_review_id is not None:
                review_id = database_session.scalar(
                    select(RawReview.id).where(
                        RawReview.platform_id == values["platform_id"],
                        RawReview.external_review_id == external_review_id,
                    )
                )

        if review_id is None:
            raise RuntimeError("Review identity conflict could not be resolved.")

        review = database_session.get(RawReview, review_id)
        if review is None:
            raise RuntimeError("Persisted review could not be loaded.")
        return review, created

    @staticmethod
    def get_product(
        database_session: Session,
        product_id: int,
    ) -> CanonicalProduct | None:
        return database_session.scalar(
            select(CanonicalProduct).where(
                CanonicalProduct.id == product_id,
                CanonicalProduct.is_active.is_(True),
            )
        )

    @staticmethod
    def list_review_texts(
        database_session: Session,
        *,
        product_id: int,
        limit: int,
    ) -> list[str]:
        """Return stored review text for one product, newest ids first."""

        statement = (
            select(RawReview.review_text)
            .join(
                ProductListing,
                ProductListing.id == RawReview.product_listing_id,
            )
            .join(
                ProductVariant,
                ProductVariant.id == ProductListing.product_variant_id,
            )
            .where(
                ProductVariant.canonical_product_id == product_id,
                RawReview.review_text.is_not(None),
                func.length(func.trim(RawReview.review_text)) > 0,
            )
            .order_by(RawReview.id.desc())
            .limit(limit)
        )
        return [
            text.strip()
            for text in database_session.scalars(statement)
            if isinstance(text, str) and text.strip()
        ]

    @staticmethod
    def listing_belongs_to_product(
        database_session: Session,
        *,
        listing_id: int,
        product_id: int,
    ) -> bool:
        return database_session.scalar(
            select(ProductListing.id)
            .join(
                ProductVariant,
                ProductVariant.id == ProductListing.product_variant_id,
            )
            .where(
                ProductListing.id == listing_id,
                ProductVariant.canonical_product_id == product_id,
            )
        ) is not None

    @staticmethod
    def list_product_reviews(
        database_session: Session,
        *,
        product_id: int,
        listing_id: int | None,
        offset: int,
        limit: int,
        platform_code: str | None = None,
    ) -> tuple[list[tuple[RawReview, str]], int]:
        filters = product_review_filters(product_id, listing_id, platform_code)

        base = (
            select(RawReview)
            .join(
                ProductListing,
                ProductListing.id == RawReview.product_listing_id,
            )
            .join(
                ProductVariant,
                ProductVariant.id == ProductListing.product_variant_id,
            )
            .where(*filters)
        )
        total = database_session.scalar(
            select(func.count()).select_from(base.subquery())
        ) or 0
        rows = database_session.execute(
            select(RawReview, Platform.code)
            .join(Platform, Platform.id == RawReview.platform_id)
            .join(
                ProductListing,
                ProductListing.id == RawReview.product_listing_id,
            )
            .join(
                ProductVariant,
                ProductVariant.id == ProductListing.product_variant_id,
            )
            .where(*filters)
            .order_by(
                RawReview.reviewed_at.desc().nulls_last(),
                RawReview.id.desc(),
            )
            .offset(offset)
            .limit(limit)
        ).all()
        return [(row[0], row[1]) for row in rows], int(total)

    @staticmethod
    def get_product_rating_aggregates(
        database_session: Session,
        *,
        product_id: int,
        listing_id: int | None,
        platform_code: str | None = None,
    ) -> tuple[float | None, dict[int, int]]:
        filters = product_review_filters(product_id, listing_id, platform_code)

        statement = (
            select(
                RawReview.rating,
                func.count(RawReview.id),
            )
            .join(
                ProductListing,
                ProductListing.id == RawReview.product_listing_id,
            )
            .join(
                ProductVariant,
                ProductVariant.id == ProductListing.product_variant_id,
            )
            .where(*filters)
            .group_by(RawReview.rating)
        )
        distribution = {rating: 0 for rating in range(1, 6)}
        weighted_total = 0
        review_total = 0
        for rating, count in database_session.execute(statement):
            distribution[int(rating)] = int(count)
            weighted_total += int(rating) * int(count)
            review_total += int(count)

        average = (
            round(weighted_total / review_total, 2)
            if review_total
            else None
        )
        return average, distribution

    @staticmethod
    def refresh_listing_aggregate(
        database_session: Session,
        *,
        listing_id: int,
    ) -> tuple[float | None, int]:
        """Recompute a listing's ``rating`` and ``review_count`` from raw reviews.

        Returns the new ``(average_rating, review_count)`` so callers can
        report or log the change. Persists the values on the
        ``product_listings`` row and flushes; the enclosing transaction
        owns the commit.
        """

        statement = select(
            func.count(RawReview.id),
            func.avg(RawReview.rating),
        ).where(RawReview.product_listing_id == listing_id)
        review_count, average_rating = database_session.execute(
            statement,
        ).one()

        review_count = int(review_count or 0)
        rounded_average = (
            round(float(average_rating), 2)
            if average_rating is not None
            else None
        )

        listing = database_session.get(ProductListing, listing_id)
        if listing is None:
            return rounded_average, review_count

        listing.rating = rounded_average
        listing.review_count = review_count
        database_session.flush()
        return rounded_average, review_count
