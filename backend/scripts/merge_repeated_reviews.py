"""Merge reviews that were stored twice because the store moved their date.

PriceOye shows the same review with a date one to three days apart on
different crawls. The review fingerprint includes the date, so until 2 Dec
2026 each shift stored the review again, and review-risk then flagged both
rows as copied text. Ingestion now recognises the shifted review
(ReviewRepository.find_date_shifted_review); this script merges the copies
stored before that.

Run from backend/:

    python -m scripts.merge_repeated_reviews            (dry run: shows the pairs)
    python -m scripts.merge_repeated_reviews --apply    (merges them)
    python -m scripts.reanalyze_reviews --apply         (then re-score the reviews)

Same rule as ingestion: same listing, no store review ID, same reviewer name
(any case), same rating, same text, dates at most DATE_SHIFT_DAYS apart. The
oldest row (lowest id) is kept; a store reply on a deleted copy is moved to it.
Deleted copies take their review analyses with them. Listing rating and
review count are recomputed. Safe to run again.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.raw_review import RawReview
from app.repositories.review_repository import DATE_SHIFT_DAYS, ReviewRepository


def find_repeats(reviews: list[RawReview]) -> list[tuple[RawReview, RawReview]]:
    """Return (kept, copy) pairs; each copy joins the oldest matching kept row."""

    groups: dict[tuple, list[RawReview]] = defaultdict(list)
    for review in sorted(reviews, key=lambda item: item.id):
        if review.external_review_id is None and review.reviewer_display_name and review.reviewed_at:
            key = (
                review.product_listing_id,
                review.reviewer_display_name.lower(),
                review.rating,
                review.review_text,
            )
            groups[key].append(review)

    window = timedelta(days=DATE_SHIFT_DAYS)
    pairs = []
    for rows in groups.values():
        kept: list[RawReview] = []
        for review in rows:
            match = next((row for row in kept if abs(row.reviewed_at - review.reviewed_at) <= window), None)
            if match is None:
                kept.append(review)
            else:
                pairs.append((match, review))
    return pairs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--apply", action="store_true", help="merge the copies (default is a dry run)")
    args = parser.parse_args()

    with SessionLocal() as session:
        reviews = list(
            session.scalars(
                select(RawReview).where(
                    RawReview.external_review_id.is_(None),
                    RawReview.reviewer_display_name.is_not(None),
                )
            ).all()
        )
        pairs = find_repeats(reviews)
        listings = sorted({kept.product_listing_id for kept, _ in pairs})
        print(f"reviews checked (no store review ID, reviewer name known): {len(reviews)}")
        print(f"copies of an older review: {len(pairs)} on {len(listings)} listings")
        for kept, copy in pairs[:5]:
            print(
                f"  keep #{kept.id} ({kept.reviewed_at.date()}), delete #{copy.id} "
                f"({copy.reviewed_at.date()}): {kept.reviewer_display_name}: {(kept.review_text or '')[:60]!r}"
            )

        if not args.apply:
            print("\ndry run: nothing written. Add --apply to merge.")
            return

        for kept, copy in pairs:
            reply = (copy.raw_metadata or {}).get("store_reply")
            if reply and not (kept.raw_metadata or {}).get("store_reply"):
                kept.raw_metadata = {**(kept.raw_metadata or {}), "store_reply": reply}
            session.delete(copy)
        session.flush()
        repository = ReviewRepository()
        for listing_id in listings:
            repository.refresh_listing_aggregate(session, listing_id=listing_id)
        session.commit()
        print(f"\ndeleted {len(pairs)} copies; recomputed {len(listings)} listings.")
        print("Next: python -m scripts.reanalyze_reviews --apply")


if __name__ == "__main__":
    main()
