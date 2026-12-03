"""Remove spec values that were cut from the wrong row of a spec sheet.

Some stores publish specifications as one flattened text, and the parser
sometimes cut a value across row boundaries: "chipset: Weight (g) CPU",
"battery: : OctaCore", "nfc: Android Form Factor Accelerometer ...".
normalize_specifications now checks each canonical field
(smartphone_normalization.plausible_spec_value); this script applies the same
check to the specifications already stored on canonical products.

Run from backend/:

    python -m scripts.clean_specifications            (dry run: shows changes)
    python -m scripts.clean_specifications --apply    (writes them)

Fields outside the canonical list are left as they are. Safe to run again.
"""

from __future__ import annotations

import argparse
from collections import Counter

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.canonical_product import CanonicalProduct
from app.services.smartphone_normalization import plausible_spec_value


def cleaned(specifications: dict) -> dict:
    result = {}
    for key, value in (specifications or {}).items():
        if isinstance(value, str):
            value = plausible_spec_value(key, value)
            if value is None:
                continue
        result[key] = value
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--apply", action="store_true", help="write the changes (default is a dry run)")
    args = parser.parse_args()

    with SessionLocal() as session:
        products = session.scalars(select(CanonicalProduct).order_by(CanonicalProduct.id)).all()
        removed, shortened, touched = Counter(), Counter(), []
        for product in products:
            before = product.specifications or {}
            after = cleaned(before)
            if after == before:
                continue
            touched.append((product, after))
            for key, value in before.items():
                if key not in after:
                    removed[key] += 1
                elif after[key] != value:
                    shortened[key] += 1

        print(f"products checked: {len(products)}; products changed: {len(touched)}")
        print("values removed:", dict(removed.most_common()))
        print("values trimmed:", dict(shortened.most_common()))
        for product, after in touched[:5]:
            changes = {
                key: (str(value)[:50], after.get(key))
                for key, value in (product.specifications or {}).items()
                if after.get(key) != value
            }
            print(f"  #{product.id} {product.name}: {changes}")

        if not args.apply:
            print("\ndry run: nothing written. Add --apply to write.")
            return
        for product, after in touched:
            product.specifications = after
        session.commit()
        print(f"\ncleaned {len(touched)} products.")


if __name__ == "__main__":
    main()
