"""Mark listings unavailable whose price is outside their category's range.

Since 3 Dec 2026 the scraper rejects such offers (CATEGORY_PRICE_RANGES in
vextro_scraper/pipelines.py: a Daraz "#TEST TITLE#" at Rs. 49, a phone body
at Rs. 500, a PriceOye placeholder at Rs. 32 million). This script applies
the same ranges to listings stored before, so they stop counting as the
lowest price. Nothing is deleted; price history stays.

Run from backend/:

    python -m scripts.retire_implausible_prices            (dry run)
    python -m scripts.retire_implausible_prices --apply
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.canonical_product import CanonicalProduct
from app.models.category import Category
from app.models.product_listing import ProductListing
from app.models.product_variant import ProductVariant

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "vextro_scraper"))
from vextro_scraper.pipelines import CATEGORY_PRICE_RANGES  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--apply", action="store_true", help="write the changes (default is a dry run)")
    args = parser.parse_args()

    with SessionLocal() as session:
        rows = session.execute(
            select(ProductListing, Category.slug)
            .join(ProductVariant, ProductVariant.id == ProductListing.product_variant_id)
            .join(CanonicalProduct, CanonicalProduct.id == ProductVariant.canonical_product_id)
            .join(Category, Category.id == CanonicalProduct.category_id)
            .where(ProductListing.is_available.is_(True))
        ).all()
        outside = [
            (listing, slug)
            for listing, slug in rows
            if slug in CATEGORY_PRICE_RANGES
            and not CATEGORY_PRICE_RANGES[slug][0] <= float(listing.current_price) <= CATEGORY_PRICE_RANGES[slug][1]
        ]
        print(f"available listings checked: {len(rows)}; outside their category range: {len(outside)}")
        for listing, slug in outside:
            print(f"  #{listing.id} {slug} Rs. {listing.current_price:,.0f}: {listing.title[:70]}")
        if not args.apply:
            print("\ndry run: nothing written. Add --apply to write.")
            return
        for listing, _ in outside:
            listing.is_available = False
        session.commit()
        print(f"\nmarked {len(outside)} listings unavailable.")


if __name__ == "__main__":
    main()
