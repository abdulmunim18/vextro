"""Correct Shophive laptops whose RAM was stored as their storage.

Shophive names laptops "... 32GB RAM 2TB SSD ...". The old name parser took
the first figure, 32GB, for storage and dropped the rest, so these variants
say "32 GB storage, RAM unknown". The parser now reads the labels. This
script reads each Shophive laptop's product URL (which keeps the full name)
with that parser, and corrects the variant its listing belongs to:

* when no other variant of the product already has the corrected
  configuration, the variant's RAM and storage are corrected in place;
* when one does, the listing moves to that variant and the emptied variant
  is switched off (``is_active = false``); nothing is deleted.

The product's own ``storage_capacity`` specification is corrected when it
holds the misread figure.

Run from backend/:

    python -m scripts.repair_laptop_memory            (dry run: shows changes)
    python -m scripts.repair_laptop_memory --apply    (writes them)

Safe to run again: corrected listings no longer differ.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.canonical_product import CanonicalProduct
from app.models.category import Category
from app.models.platform import Platform
from app.models.product_listing import ProductListing
from app.models.product_variant import ProductVariant
from app.services.variant_identity import configuration_key, variant_identity

SCRAPER_ROOT = Path(__file__).resolve().parents[2] / "vextro_scraper"
if str(SCRAPER_ROOT) not in sys.path:
    sys.path.insert(0, str(SCRAPER_ROOT))

from vextro_scraper.spiders.shophive_spider import parse_name  # noqa: E402


def stated_memory(product_url: str) -> tuple[int | None, int | None]:
    """RAM and storage named in a Shophive product URL's slug."""

    slug = product_url.rstrip("/").rsplit("/", 1)[-1]
    _, ram_gb, storage_gb, _ = parse_name(slug.replace("-", " "))
    return ram_gb, storage_gb


def corrected_key(variant: ProductVariant, ram_gb: int | None, storage_gb: int) -> str:
    return configuration_key(
        variant_identity(variant.variant_attributes, ram_gb=ram_gb, storage_gb=storage_gb)
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--apply", action="store_true", help="write the changes (default is a dry run)")
    args = parser.parse_args()

    with SessionLocal() as session:
        listings = session.scalars(
            select(ProductListing)
            .join(Platform, Platform.id == ProductListing.platform_id)
            .join(ProductVariant, ProductVariant.id == ProductListing.product_variant_id)
            .join(CanonicalProduct, CanonicalProduct.id == ProductVariant.canonical_product_id)
            .join(Category, Category.id == CanonicalProduct.category_id)
            .where(Platform.code == "shophive", Category.slug == "laptops")
            .order_by(ProductListing.id)
        ).all()

        outcome = Counter()
        lines = []
        for listing in listings:
            variant = listing.product_variant
            ram_gb, storage_gb = stated_memory(listing.product_url)
            if storage_gb is None or (ram_gb, storage_gb) == (variant.ram_gb, variant.storage_gb):
                continue

            product = variant.canonical_product
            misread = variant.storage_gb
            key = corrected_key(variant, ram_gb, storage_gb)
            twin = next(
                (
                    other
                    for other in product.variants
                    if other.id != variant.id
                    and other.configuration_key == key
                    and other.color == variant.color
                    and other.condition == variant.condition
                ),
                None,
            )
            others_on_variant = [item for item in variant.listings if item.id != listing.id]

            if twin is not None:
                action = f"move listing to variant #{twin.id}"
                outcome["moved"] += 1
            elif others_on_variant:
                action = "skip: other listings share this variant"
                outcome["skipped"] += 1
            else:
                action = "correct variant in place"
                outcome["corrected"] += 1

            lines.append(
                f"  #{product.id} {product.name[:40]} | variant #{variant.id}: "
                f"RAM {variant.ram_gb} / storage {variant.storage_gb} -> "
                f"RAM {ram_gb} / storage {storage_gb} | {action}"
            )

            if not args.apply or action.startswith("skip"):
                continue

            if twin is not None:
                listing.product_variant_id = twin.id
                variant.is_active = False
            else:
                variant.ram_gb = ram_gb
                variant.storage_gb = storage_gb

            specifications = dict(product.specifications or {})
            if specifications.get("storage_capacity") == f"{misread}GB":
                specifications["storage_capacity"] = (
                    f"{storage_gb // 1024}TB" if storage_gb % 1024 == 0 else f"{storage_gb}GB"
                )
                product.specifications = specifications
                outcome["product specs corrected"] += 1

        print(f"Shophive laptop listings checked: {len(listings)}")
        print("\n".join(lines) or "  nothing to correct")
        print("summary:", dict(outcome))

        if not args.apply:
            print("\ndry run: nothing written. Add --apply to write.")
            return
        session.commit()
        print("\nchanges written.")


if __name__ == "__main__":
    main()
