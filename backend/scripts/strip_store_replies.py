"""Remove PriceOye's own replies from stored PriceOye review text.

Until 2 Dec 2026 the PriceOye spider joined the store's reply ("Dear Valued
Customer, We're glad to hear ... Team PriceOye") onto the customer's review,
because both use the same CSS class. The spider is fixed; this script repairs
the rows it stored before the fix.

Run from backend/:

    python -m scripts.strip_store_replies            (dry run: shows the changes)
    python -m scripts.strip_store_replies --apply    (writes them)
    python -m scripts.reanalyze_reviews --apply      (then re-score the reviews)

For each changed review the script:
- keeps only the customer's text (None if the review was the reply alone),
- moves the reply to raw_metadata["store_reply"],
- recomputes review_fingerprint, which includes the text, so the next crawl
  recognises the review instead of storing it again,
- if the same review is also stored without the reply (the page showed it
  twice, or it was stored before the store replied, or a crawl after the fix
  stored it again), keeps the older row and deletes the newer one (its review
  analyses go with it),
- recomputes rating and review count of the listings it touched.

Safe to run again: repaired rows no longer match.
"""

from __future__ import annotations

import argparse
from datetime import UTC
import re

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.platform import Platform
from app.models.product_listing import ProductListing
from app.models.raw_review import RawReview
from app.repositories.review_repository import ReviewRepository
from app.services.review_normalization import build_review_fingerprint, normalize_review_text

PLATFORM_CODE = "priceoye"
# The reply opens with a salutation to the customer and mentions PriceOye.
DEAR_CUSTOMER = re.compile(r"\bDear\s+(?:Valued\s+|Valuable\s+)?Customer\b", re.IGNORECASE)
# A few replies have no salutation; they thank the customer and are signed
# "Team PriceOye" (this exact casing; customers write "team priceoye").
TEAM_SIGNATURE = re.compile(r"Team PriceOye\W*$")
THANK_YOU_FOR = re.compile(r"\bThank you for (?:your|sharing)\b")
REPLY_LIMIT = 2000


def split_store_reply(text: str | None) -> tuple[str | None, str] | None:
    """Return (customer text, store reply), or None when no reply is found."""

    if not text:
        return None
    start = None
    salutations = list(DEAR_CUSTOMER.finditer(text))
    if salutations and "priceoye" in text[salutations[-1].start():].casefold():
        start = salutations[-1].start()
    elif TEAM_SIGNATURE.search(text):
        thanks = list(THANK_YOU_FOR.finditer(text))
        if thanks:
            start = thanks[-1].start()
    if start is None:
        return None
    return normalize_review_text(text[:start]), text[start:].strip()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--apply", action="store_true", help="write the changes (default is a dry run)")
    args = parser.parse_args()

    with SessionLocal() as session:
        platform = session.scalar(select(Platform).where(Platform.code == PLATFORM_CODE))
        if platform is None:
            print("PriceOye platform not found; nothing to do.")
            return
        rows = session.execute(
            select(RawReview, ProductListing.external_id)
            .join(ProductListing, ProductListing.id == RawReview.product_listing_id)
            .where(RawReview.platform_id == platform.id, RawReview.review_text.is_not(None))
            .order_by(RawReview.id)
        ).all()

        changes = []
        for review, listing_external_id in rows:
            split = split_store_reply(review.review_text)
            if split is None:
                continue
            customer_text, reply = split
            fingerprint = build_review_fingerprint(
                platform_code=PLATFORM_CODE,
                listing_external_id=listing_external_id,
                external_review_id=review.external_review_id,
                reviewer_external_id=review.reviewer_external_id,
                reviewer_display_name=review.reviewer_display_name,
                rating=review.rating,
                review_text=customer_text,
                reviewed_at=review.reviewed_at.astimezone(UTC) if review.reviewed_at else None,
            )
            changes.append((review, customer_text, reply, fingerprint))

        copies = {
            existing.review_fingerprint: existing
            for existing in session.scalars(
                select(RawReview).where(
                    RawReview.platform_id == platform.id,
                    RawReview.review_fingerprint.in_([change[3] for change in changes]),
                )
            ).all()
        }
        # A review stored twice (once without, once with the reply) becomes one
        # review again. The older row (lower id) is kept with the clean text
        # and the reply; the other row is deleted with its analyses.
        changing_ids = {change[0].id for change in changes}
        duplicates = []
        repaired = []
        for review, customer_text, reply, fingerprint in changes:
            copy = copies.get(fingerprint)
            if copy is None or copy.id in changing_ids:
                repaired.append((review, customer_text, reply, fingerprint))
            elif copy.id < review.id:
                duplicates.append(review)
                repaired.append((copy, copy.review_text, reply, fingerprint))
            else:
                duplicates.append(copy)
                repaired.append((review, customer_text, reply, fingerprint))

        print(f"PriceOye reviews with text: {len(rows)}")
        print(f"reviews with the store reply joined on: {len(changes)}")
        print(f"  of which the reply was the whole text: {sum(1 for c in changes if c[1] is None)}")
        print(f"reviews stored twice, newer copy deleted: {len(duplicates)} (ids {sorted(d.id for d in duplicates)})")
        print(f"listings touched: {len({c[0].product_listing_id for c in changes})}")
        unusual = [c for c in changes if not DEAR_CUSTOMER.search(c[2])]
        for review, customer_text, reply, _ in changes[:3] + unusual:
            print(f"\n  #{review.id} customer: {customer_text!r}\n  #{review.id} reply:    {reply[:110]!r}")

        if not args.apply:
            print("\ndry run: nothing written. Add --apply to write.")
            return

        for duplicate in duplicates:
            session.delete(duplicate)
        session.flush()
        for review, customer_text, reply, fingerprint in repaired:
            review.review_text = customer_text
            review.review_fingerprint = fingerprint
            review.raw_metadata = {**(review.raw_metadata or {}), "store_reply": reply[:REPLY_LIMIT]}
        session.flush()
        repository = ReviewRepository()
        for listing_id in sorted({c[0].product_listing_id for c in changes}):
            repository.refresh_listing_aggregate(session, listing_id=listing_id)
        session.commit()
        print(f"\nrepaired {len(repaired)} reviews, deleted {len(duplicates)} newer copies.")
        print("Next: python -m scripts.reanalyze_reviews --apply")


if __name__ == "__main__":
    main()
