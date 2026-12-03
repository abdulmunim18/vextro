"""Golden set for product matching (Module 2): human labels, then P/R/F1.

Step 1, export pairs for a person to label (run from backend/):

    python -m scripts.matching_golden_set export --per-category 10

  Writes ml/datasets/matching/matching_labelling_sheet.csv. Each row is a
  store listing next to a catalogue product and variant. Fill "label" with
  same (same product AND same RAM/storage), different, or unsure. A second
  person may fill "label_2" without looking at "label". The sheet does not
  say what VEXTRO decided; that is in matching_labelling_key.json.

Step 2, after labelling:

    python -m scripts.matching_golden_set evaluate

  Writes ml/artifacts/matching/golden_evaluation.json with precision, recall
  and F1 per category and overall, the mistakes, and Cohen's kappa between
  label and label_2 when both are filled.

Sampling, per category: 60% of rows are a listing with the product variant
VEXTRO matched it to (VEXTRO says "same"); 40% are a listing with the most
similar *other* product of the same brand and category (VEXTRO says
"different"). Recall is therefore measured on these hard pairs only, not on
every possible pair in the catalogue; the result file says so.
"""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from difflib import SequenceMatcher
import json
from pathlib import Path
import random
from statistics import median

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.canonical_product import CanonicalProduct
from app.models.category import Category
from app.models.platform import Platform
from app.models.product_listing import ProductListing
from app.models.product_variant import ProductVariant

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPOSITORY_ROOT / "ml" / "datasets" / "matching"
SHEET_PATH = DATA_DIR / "matching_labelling_sheet.csv"
KEY_PATH = DATA_DIR / "matching_labelling_key.json"
RESULT_PATH = REPOSITORY_ROOT / "ml" / "artifacts" / "matching" / "golden_evaluation.json"
SEED = 11
LABELS = {"same", "different", "unsure"}
COLUMNS = [
    "pair_id", "category", "store", "listing_title", "listing_price",
    "catalogue_product", "catalogue_variant", "catalogue_typical_price",
    "label", "label_2", "note",
]


def describe_variant(variant: ProductVariant) -> str:
    parts = []
    if variant.ram_gb:
        parts.append(f"{variant.ram_gb}GB RAM")
    if variant.storage_gb:
        parts.append(f"{variant.storage_gb}GB storage")
    if variant.color:
        parts.append(variant.color)
    return ", ".join(parts) or "no options stated"


def similarity(first: str, second: str) -> float:
    return SequenceMatcher(None, first.casefold(), second.casefold()).ratio()


def export(per_category: int) -> None:
    if SHEET_PATH.exists():
        raise SystemExit(f"{SHEET_PATH.name} already exists; it may hold labels. Move it away first.")
    rng = random.Random(SEED)
    with SessionLocal() as session:
        rows = session.execute(
            select(ProductListing, ProductVariant, CanonicalProduct, Category.slug, Platform.name)
            .join(ProductVariant, ProductVariant.id == ProductListing.product_variant_id)
            .join(CanonicalProduct, CanonicalProduct.id == ProductVariant.canonical_product_id)
            .join(Category, Category.id == CanonicalProduct.category_id)
            .join(Platform, Platform.id == ProductListing.platform_id)
            .where(ProductListing.is_available.is_(True), CanonicalProduct.is_active.is_(True))
        ).all()
        variants_by_product: dict[int, list[ProductVariant]] = defaultdict(list)
        prices_by_variant: dict[int, list[float]] = defaultdict(list)
        products: dict[int, CanonicalProduct] = {}
        by_category: dict[str, list] = defaultdict(list)
        for listing, variant, product, slug, store in rows:
            products[product.id] = product
            if variant not in variants_by_product[product.id]:
                variants_by_product[product.id].append(variant)
            prices_by_variant[variant.id].append(float(listing.current_price))
            by_category[slug].append((listing, variant, product, store))

        def typical_price(variant_id: int, skip: float | None = None) -> str:
            prices = list(prices_by_variant.get(variant_id, []))
            if skip is not None and skip in prices and len(prices) > 1:
                prices.remove(skip)
            return f"{median(prices):,.0f}" if prices else ""

        sheet, key = [], {}
        same_quota = round(per_category * 0.6)
        for slug in sorted(by_category):
            candidates = by_category[slug][:]
            rng.shuffle(candidates)
            chosen_same, chosen_different = [], []
            for listing, variant, product, store in candidates:
                if len(chosen_same) < same_quota:
                    chosen_same.append((listing, variant, product, store, variant, product))
                    continue
                if len(chosen_different) >= per_category - same_quota:
                    break
                rivals = [
                    other for other in products.values()
                    if other.id != product.id and other.category_id == product.category_id
                    and other.brand_id == product.brand_id
                ]
                if not rivals:
                    continue
                rival = max(rivals, key=lambda other: similarity(listing.title, other.name))
                options = variants_by_product.get(rival.id, [])
                rival_variant = next(
                    (option for option in options
                     if option.ram_gb == variant.ram_gb and option.storage_gb == variant.storage_gb),
                    options[0] if options else None,
                )
                if rival_variant is not None:
                    chosen_different.append((listing, variant, product, store, rival_variant, rival))

            for decision, picks in (("same", chosen_same), ("different", chosen_different)):
                for listing, _variant, _product, store, shown_variant, shown_product in picks:
                    sheet.append({
                        "category": slug,
                        "store": store,
                        "listing_title": listing.title,
                        "listing_price": f"{float(listing.current_price):,.0f}",
                        "catalogue_product": shown_product.name,
                        "catalogue_variant": describe_variant(shown_variant),
                        "catalogue_typical_price": typical_price(
                            shown_variant.id,
                            float(listing.current_price) if decision == "same" else None,
                        ),
                        "_key": {
                            "vextro": decision,
                            "listing_id": listing.id,
                            "variant_id": shown_variant.id,
                            "product_id": shown_product.id,
                        },
                    })

    rng.shuffle(sheet)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with SHEET_PATH.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        for number, row in enumerate(sheet, 1):
            key[str(number)] = row.pop("_key")
            writer.writerow({"pair_id": number, **row, "label": "", "label_2": "", "note": ""})
    KEY_PATH.write_text(json.dumps({"seed": SEED, "pairs": key}, indent=2), encoding="utf-8")
    counts = defaultdict(int)
    for row in sheet:
        counts[row["category"]] += 1
    print(f"wrote {len(sheet)} pairs to {SHEET_PATH}")
    print("per category:", dict(counts))


def scores(pairs: list[tuple[str, str]]) -> dict:
    tp = sum(1 for vextro, human in pairs if vextro == "same" and human == "same")
    fp = sum(1 for vextro, human in pairs if vextro == "same" and human == "different")
    fn = sum(1 for vextro, human in pairs if vextro == "different" and human == "same")
    tn = sum(1 for vextro, human in pairs if vextro == "different" and human == "different")
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * precision * recall / (precision + recall) if precision and recall else None
    return {
        "pairs": len(pairs), "true_positive": tp, "false_positive": fp,
        "false_negative": fn, "true_negative": tn,
        "precision": round(precision, 3) if precision is not None else None,
        "recall": round(recall, 3) if recall is not None else None,
        "f1": round(f1, 3) if f1 is not None else None,
    }


def cohen_kappa(first: list[str], second: list[str]) -> float | None:
    if not first:
        return None
    observed = sum(a == b for a, b in zip(first, second)) / len(first)
    labels = set(first) | set(second)
    expected = sum((first.count(label) / len(first)) * (second.count(label) / len(second)) for label in labels)
    return round((observed - expected) / (1 - expected), 3) if expected < 1 else None


def evaluate() -> None:
    key = json.loads(KEY_PATH.read_text(encoding="utf-8"))["pairs"]
    with SHEET_PATH.open(encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    bad = [row["pair_id"] for row in rows if row["label"].strip().lower() not in LABELS]
    if bad:
        raise SystemExit(f"rows without a valid label (same/different/unsure): {', '.join(bad[:20])}")

    by_category: dict[str, list[tuple[str, str]]] = defaultdict(list)
    mistakes, first, second = [], [], []
    for row in rows:
        human = row["label"].strip().lower()
        vextro = key[row["pair_id"]]["vextro"]
        if row["label_2"].strip():
            first.append(human)
            second.append(row["label_2"].strip().lower())
        if human == "unsure":
            continue
        by_category[row["category"]].append((vextro, human))
        if vextro != human:
            mistakes.append({
                "pair_id": row["pair_id"], "category": row["category"], "vextro": vextro, "human": human,
                "listing_title": row["listing_title"], "catalogue": f"{row['catalogue_product']} ({row['catalogue_variant']})",
                "note": row["note"],
            })

    everything = [pair for pairs in by_category.values() for pair in pairs]
    result = {
        "what_was_measured": (
            "Human same/different labels on listing-to-variant pairs: VEXTRO's own matches "
            "and the most similar other product of the same brand. Recall covers these hard "
            "pairs only, not every possible pair in the catalogue."
        ),
        "labelled_pairs": len(rows),
        "unsure": sum(1 for row in rows if row["label"].strip().lower() == "unsure"),
        "overall": scores(everything),
        "per_category": {slug: scores(pairs) for slug, pairs in sorted(by_category.items())},
        "inter_annotator_kappa": cohen_kappa(first, second),
        "double_labelled_pairs": len(first),
        "mistakes": mistakes,
    }
    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULT_PATH.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({key: result[key] for key in ("overall", "inter_annotator_kappa")}, indent=2))
    print(f"full result: {RESULT_PATH}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    export_command = commands.add_parser("export")
    export_command.add_argument("--per-category", type=int, default=10)
    commands.add_parser("evaluate")
    args = parser.parse_args()
    export(args.per_category) if args.command == "export" else evaluate()


if __name__ == "__main__":
    main()
