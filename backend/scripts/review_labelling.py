"""Local labelled test set for the fake-review classifier.

Step 1, export a sample for a person to label (run from backend/):

    python -m scripts.review_labelling export --size 150

  Writes ml/datasets/fake_reviews/vextro_labelling_sheet.csv. Fill the
  "label" column with fake, real or unsure. The sheet has no model scores,
  so they cannot influence the labeller. How each review was sampled is kept
  in vextro_labelling_key.json next to it.

Step 2, after labelling:

    python -m scripts.review_labelling evaluate

  Compares the text model and the review-risk levels with the human labels
  and writes ml/artifacts/fake_review_classifier/local_evaluation.json.

Sampling: the share "model_top" takes the reviews the text model scores
highest, "rule_flagged" takes reviews the rules rate medium or high, and
"random" the rest. Without the first two the sample would hold almost no
suspicious reviews. Precision on this sample is therefore not the rate for
the whole catalogue; the evaluation reports every stratum separately.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from pathlib import Path

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.platform import Platform
from app.models.product_listing import ProductListing
from app.models.raw_review import RawReview
from app.models.review_analysis import ReviewAnalysis
from app.services.review_risk_engine import VERSION
from app.services.review_text_model import score_texts

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPOSITORY_ROOT / "ml" / "datasets" / "fake_reviews"
SHEET_PATH = DATA_DIR / "vextro_labelling_sheet.csv"
KEY_PATH = DATA_DIR / "vextro_labelling_key.json"
RESULT_PATH = REPOSITORY_ROOT / "ml" / "artifacts" / "fake_review_classifier" / "local_evaluation.json"
SEED = 7
MIN_WORDS = 3
LABELS = {"fake", "real", "unsure"}


def export(size: int) -> None:
    if SHEET_PATH.exists():
        raise SystemExit(f"{SHEET_PATH.name} already exists; it may hold labels. Move it away first.")
    model_quota, rule_quota = size // 3, size // 5
    with SessionLocal() as session:
        rows = session.execute(
            select(RawReview, Platform.code, ProductListing.title)
            .join(ProductListing, ProductListing.id == RawReview.product_listing_id)
            .join(Platform, Platform.id == ProductListing.platform_id)
        ).all()
        rows = [row for row in rows if len((row[0].review_text or "").split()) >= MIN_WORDS]
        levels = dict(
            session.execute(
                select(ReviewAnalysis.raw_review_id, ReviewAnalysis.suspicion_level).where(
                    ReviewAnalysis.analysis_version == VERSION
                )
            ).all()
        )
    scores = score_texts([row[0].review_text for row in rows])
    if scores is None:
        raise SystemExit("The text model is not available. Train it first: python -m trust_verification.train (in ml/).")
    probability = {row[0].id: scores.probabilities[index] or 0.0 for index, row in enumerate(rows)}

    chosen: dict[int, str] = {}
    for row in sorted(rows, key=lambda row: probability[row[0].id], reverse=True)[:model_quota]:
        chosen[row[0].id] = "model_top"
    flagged = [row for row in rows if levels.get(row[0].id) in ("medium", "high") and row[0].id not in chosen]
    random.Random(SEED).shuffle(flagged)
    for row in flagged[:rule_quota]:
        chosen[row[0].id] = "rule_flagged"
    rest = [row for row in rows if row[0].id not in chosen]
    random.Random(SEED + 1).shuffle(rest)
    for row in rest[: size - len(chosen)]:
        chosen[row[0].id] = "random"

    sample = [row for row in rows if row[0].id in chosen]
    random.Random(SEED + 2).shuffle(sample)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with SHEET_PATH.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(["sample_id", "review_id", "store", "product", "rating", "review_date", "review_text", "label", "note"])
        for number, (review, store, title) in enumerate(sample, 1):
            date = review.reviewed_at.date().isoformat() if review.reviewed_at else ""
            writer.writerow([number, review.id, store, title, review.rating, date, review.review_text, "", ""])
    KEY_PATH.write_text(
        json.dumps({"seed": SEED, "strata": {str(key): value for key, value in chosen.items()}}, indent=2),
        encoding="utf-8",
    )
    print(f"wrote {len(sample)} reviews to {SHEET_PATH}")


def rates(pairs: list[tuple[bool, bool]]) -> dict[str, object]:
    tp = sum(truth and flag for truth, flag in pairs)
    fp = sum(flag and not truth for truth, flag in pairs)
    fn = sum(truth and not flag for truth, flag in pairs)
    tn = sum(not truth and not flag for truth, flag in pairs)
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * precision * recall / (precision + recall) if precision and recall else None
    return {
        "reviews": len(pairs),
        "true_positive": tp, "false_positive": fp, "false_negative": fn, "true_negative": tn,
        "precision": round(precision, 4) if precision is not None else None,
        "recall": round(recall, 4) if recall is not None else None,
        "f1": round(f1, 4) if f1 is not None else None,
    }


def evaluate() -> None:
    strata = json.loads(KEY_PATH.read_text(encoding="utf-8"))["strata"]
    with SHEET_PATH.open(encoding="utf-8-sig") as handle:
        sheet = [row for row in csv.DictReader(handle)]
    bad = [row["sample_id"] for row in sheet if row["label"].strip().lower() not in LABELS]
    if bad:
        raise SystemExit(f"These rows have no valid label (fake / real / unsure): {', '.join(bad[:20])}")
    labelled = [row for row in sheet if row["label"].strip().lower() != "unsure"]
    review_ids = [int(row["review_id"]) for row in labelled]

    with SessionLocal() as session:
        reviews = {review.id: review for review in session.scalars(select(RawReview).where(RawReview.id.in_(review_ids)))}
        levels = dict(
            session.execute(
                select(ReviewAnalysis.raw_review_id, ReviewAnalysis.suspicion_level).where(
                    ReviewAnalysis.raw_review_id.in_(review_ids), ReviewAnalysis.analysis_version == VERSION
                )
            ).all()
        )
    scores = score_texts([reviews[review_id].review_text for review_id in review_ids])
    if scores is None:
        raise SystemExit("The text model is not available.")

    truth = {review_id: row["label"].strip().lower() == "fake" for review_id, row in zip(review_ids, labelled)}
    model_flag = {
        review_id: (scores.probabilities[index] or 0.0) >= scores.threshold for index, review_id in enumerate(review_ids)
    }
    rule_flag = {review_id: levels.get(review_id) in ("medium", "high") for review_id in review_ids}

    result: dict[str, object] = {
        "model_version": scores.model_version,
        "threshold": scores.threshold,
        "review_risk_version": VERSION,
        "labels": {
            "fake": sum(truth.values()),
            "real": len(truth) - sum(truth.values()),
            "unsure_excluded": len(sheet) - len(labelled),
        },
        "text_model_all": rates([(truth[i], model_flag[i]) for i in review_ids]),
        "review_risk_medium_or_high_all": rates([(truth[i], rule_flag[i]) for i in review_ids]),
        "by_stratum": {},
        "note": "Sample is enriched with model-top and rule-flagged reviews; see the 'random' stratum for catalogue-like rates.",
    }
    for stratum in ("model_top", "rule_flagged", "random"):
        ids = [i for i in review_ids if strata.get(str(i)) == stratum]
        result["by_stratum"][stratum] = {
            "text_model": rates([(truth[i], model_flag[i]) for i in ids]),
            "review_risk": rates([(truth[i], rule_flag[i]) for i in ids]),
        }
    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULT_PATH.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    export_command = commands.add_parser("export")
    export_command.add_argument("--size", type=int, default=150)
    commands.add_parser("evaluate")
    args = parser.parse_args()
    export(args.size) if args.command == "export" else evaluate()


if __name__ == "__main__":
    main()
