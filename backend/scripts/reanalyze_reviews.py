"""Score every stored review with the current review-risk version, then
recalculate every seller's trust score.

Run from backend/ after pulling a new review-risk version or a new text model:

    python -m scripts.reanalyze_reviews            (dry run: counts only)
    python -m scripts.reanalyze_reviews --apply    (writes the results)

Older versions' results stay in review_analyses; nothing is deleted. Each
listing is committed on its own, so the script can be stopped and run again.
"""

from __future__ import annotations

import argparse
from collections import Counter

from sqlalchemy import distinct, func, select

from app.core.database import SessionLocal
from app.models.product_listing import ProductListing
from app.models.raw_review import RawReview
from app.models.review_analysis import ReviewAnalysis
from app.models.seller import Seller
from app.services.review_analysis_service import ReviewAnalysisService
from app.services.review_risk_engine import VERSION
from app.services.review_text_model import score_texts
from app.services.seller_trust_service import SellerTrustService


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--apply", action="store_true", help="write results (default is a dry run)")
    args = parser.parse_args()

    model = score_texts(["model availability check"])
    print(f"review-risk version: {VERSION}")
    print("text model:", f"{model.model_version} (threshold {model.threshold})" if model else "NOT AVAILABLE, rule signals only")

    with SessionLocal() as session:
        listing_ids = list(session.scalars(select(distinct(RawReview.product_listing_id))).all())
        seller_ids = list(
            session.scalars(
                select(distinct(ProductListing.seller_id)).where(
                    ProductListing.id.in_(listing_ids), ProductListing.seller_id.is_not(None)
                )
            ).all()
        )
        print(f"listings with reviews: {len(listing_ids)}; sellers on them: {len(seller_ids)}")
        if not args.apply:
            print("dry run: nothing written. Add --apply to score.")
            return

        service = ReviewAnalysisService()
        reviews = 0
        for position, listing_id in enumerate(listing_ids, 1):
            reviews += service.analyze_listing(session, listing_id)
            session.commit()
            if position % 100 == 0:
                print(f"  {position}/{len(listing_ids)} listings, {reviews} reviews")

        trust = SellerTrustService()
        for seller_id in seller_ids:
            trust.recalculate(session, seller_id)
            session.commit()

        levels = Counter(
            dict(
                session.execute(
                    select(ReviewAnalysis.suspicion_level, func.count())
                    .where(ReviewAnalysis.analysis_version == VERSION)
                    .group_by(ReviewAnalysis.suspicion_level)
                ).all()
            )
        )
        total_sellers = session.scalar(select(func.count()).select_from(Seller))
        print(f"scored {reviews} reviews: low={levels['low']} medium={levels['medium']} high={levels['high']}")
        print(f"recalculated {len(seller_ids)} of {total_sellers} sellers (the others have no reviews)")


if __name__ == "__main__":
    main()
