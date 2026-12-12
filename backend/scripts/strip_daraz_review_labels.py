"""Remove Daraz's review-form labels from stored Daraz review text.

Daraz's guided review form sends the buyer's answers as one text with the
form's box names in it ("Content:good Subcategory:good Depth:good"). Until
12 Dec 2026 the Daraz spider stored that text as it came. The spider now
removes the labels; this script repairs the rows stored before the fix.

Run from backend/:

    python -m scripts.strip_daraz_review_labels            (dry run: shows the changes)
    python -m scripts.strip_daraz_review_labels --apply    (writes them and re-scores)

For each changed review the script:
- keeps the buyer's answers and removes only the labels (None if nothing is left),
- keeps the text as Daraz sent it in raw_metadata["daraz_form_text"],
- leaves review_fingerprint alone: Daraz reviews are identified by Daraz's own
  review id, not by their text.

With --apply it then re-scores every review on the listings it touched with
the current review-risk version (older results are overwritten, not added) and
recalculates the trust score of the sellers on those listings.

Safe to run again: repaired rows no longer match.
"""

from __future__ import annotations

import argparse
import re

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.platform import Platform
from app.models.product_listing import ProductListing
from app.models.raw_review import RawReview
from app.services.review_analysis_service import ReviewAnalysisService
from app.services.seller_trust_service import SellerTrustService

PLATFORM_CODE = "daraz"
# The same rule as the spider (vextro_scraper/spiders/daraz_spider.py): Daraz
# writes the labels capitalised; a buyer's lower-case "content:" stays.
DARAZ_REVIEW_FORM_LABEL = re.compile(r"\b(?:Content|Subcategory|Depth)\s*:\s*")
ORIGINAL_LIMIT = 10000


def strip_labels(text: str | None) -> str | None:
    """Return the text without Daraz's form labels (None if nothing is left)."""

    if not text:
        return text
    cleaned = " ".join(DARAZ_REVIEW_FORM_LABEL.sub(" ", text).split())
    return cleaned or None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--apply", action="store_true", help="write the changes (default is a dry run)")
    args = parser.parse_args()

    with SessionLocal() as session:
        platform = session.scalar(select(Platform).where(Platform.code == PLATFORM_CODE))
        if platform is None:
            print("Daraz platform not found; nothing to do.")
            return
        reviews = session.scalars(
            select(RawReview)
            .where(RawReview.platform_id == platform.id, RawReview.review_text.is_not(None))
            .order_by(RawReview.id)
        ).all()

        changes = [
            (review, strip_labels(review.review_text))
            for review in reviews
            if DARAZ_REVIEW_FORM_LABEL.search(review.review_text)
        ]
        listing_ids = sorted({review.product_listing_id for review, _ in changes})

        print(f"Daraz reviews with text: {len(reviews)}")
        print(f"reviews with Daraz's form labels: {len(changes)}")
        print(f"  of which nothing is left but the labels: {sum(1 for _, c in changes if c is None)}")
        print(f"listings touched: {len(listing_ids)}")
        for review, cleaned in changes[:5]:
            print(f"\n  #{review.id} before: {review.review_text[:100]!r}\n  #{review.id} after:  {(cleaned or '')[:100]!r}")

        if not args.apply:
            print("\ndry run: nothing written. Add --apply to write.")
            return

        for review, cleaned in changes:
            review.raw_metadata = {
                **(review.raw_metadata or {}),
                "daraz_form_text": review.review_text[:ORIGINAL_LIMIT],
            }
            review.review_text = cleaned
        session.commit()
        print(f"\nrepaired {len(changes)} reviews.")

        analysis = ReviewAnalysisService()
        scored = 0
        for listing_id in listing_ids:
            scored += analysis.analyze_listing(session, listing_id)
            session.commit()
        print(f"re-scored {scored} reviews on {len(listing_ids)} listings.")

        seller_ids = sorted(
            set(
                session.scalars(
                    select(ProductListing.seller_id).where(
                        ProductListing.id.in_(listing_ids), ProductListing.seller_id.is_not(None)
                    )
                ).all()
            )
        )
        trust = SellerTrustService()
        for seller_id in seller_ids:
            trust.recalculate(session, seller_id)
            session.commit()
        print(f"recalculated trust of {len(seller_ids)} sellers.")


if __name__ == "__main__":
    main()
