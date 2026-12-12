"""Measure aspect sentiment against labels written by a person.

    python -m sentiment.evaluate_aspects sample    writes the sheet to label
    python -m sentiment.evaluate_aspects score     scores the labelled rows

In the sheet, write positive, negative, neutral or mixed under quality,
shipping and durability when the review talks about it, leave the cell empty
when it does not, and put y under ``done``. Only rows marked done are scored.
The sheet carries no model output, so the labels are not led by it.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from sentiment.aspects import ASPECTS, NOT_MENTIONED, mentioned_aspects, split_aspect_clauses
from sentiment.evaluation_metrics import macro_f1
from sentiment.multilingual_data import ML_ROOT, build_dataset

SHEET = ML_ROOT / "datasets" / "aspect_labels" / "aspect_labels.csv"
RESULT = ML_ROOT / "artifacts" / "sentiment_multilingual" / "aspect_evaluation.json"
COLUMNS = ("id", "source", "review", *ASPECTS, "done")
VALUES = {"positive", "negative", "neutral", "mixed"}
SEED = 42


def sample(path: Path, size: int = 200) -> int:
    """Held-out and stored reviews; a quarter without any aspect keyword."""

    if path.exists():
        raise SystemExit(f"{path} already exists; it may hold labels, so it is not overwritten.")
    data = build_dataset()
    data = data[(data["source"] == "vextro_reviews") | (data["split"] == "test")]
    data = data[data["text"].str.split().str.len() >= 3].sample(frac=1, random_state=SEED)
    # Stored VEXTRO reviews first: they are what the application shows.
    data = data.assign(other=data["source"] != "vextro_reviews").sort_values("other", kind="stable")
    keyword = data["text"].map(lambda text: any(mentioned_aspects(c) for c in split_aspect_clauses(text)))
    without = size // 4
    chosen = list(data[keyword].head(size - without).itertuples()) + list(data[~keyword].head(without).itertuples())
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(COLUMNS)
        order = sorted(chosen, key=lambda row: (row.other, row.Index))
        for number, row in enumerate(order, start=1):
            writer.writerow([number, row.source, row.text, "", "", "", ""])
    return len(chosen)


def read_labels(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = [row for row in csv.DictReader(handle) if row["done"].strip().lower() in {"y", "yes", "1"}]
    for row in rows:
        for aspect in ASPECTS:
            value = row[aspect].strip().lower()
            if value and value not in VALUES:
                raise SystemExit(f"Row {row['id']}: '{row[aspect]}' under {aspect} is not {sorted(VALUES)} or empty.")
            row[aspect] = value or NOT_MENTIONED
    return rows


def score(rows: list[dict[str, str]], predicted: list[dict[str, str]]) -> dict[str, object]:
    """Was each aspect found, and where both found it, was the sentiment right."""

    report: dict[str, object] = {"labelled_reviews": len(rows)}
    for aspect in ASPECTS:
        gold = [row[aspect] for row in rows]
        made = [row[aspect] for row in predicted]
        said = sum(m != NOT_MENTIONED for m in made)
        real = sum(g != NOT_MENTIONED for g in gold)
        both = [(g, m) for g, m in zip(gold, made) if NOT_MENTIONED not in (g, m)]
        single = [(g, m) for g, m in both if "mixed" not in (g, m)]
        report[aspect] = {
            "reviews_that_mention_it": real,
            "detection_precision": round(len(both) / said, 4) if said else None,
            "detection_recall": round(len(both) / real, 4) if real else None,
            "sentiment_compared": len(both),
            "sentiment_accuracy": round(sum(g == m for g, m in both) / len(both), 4) if both else None,
            "sentiment_macro_f1": round(macro_f1(*zip(*single)), 4) if single else None,
        }
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m sentiment.evaluate_aspects")
    parser.add_argument("command", choices=("sample", "score"))
    parser.add_argument("--sheet", type=Path, default=SHEET)
    args = parser.parse_args(argv)
    if args.command == "sample":
        print(f"wrote {sample(args.sheet)} reviews to {args.sheet}")
        return 0
    rows = read_labels(args.sheet)
    if not rows:
        raise SystemExit("No row is marked done yet.")

    from sentiment.classifier import load_classifier
    from sentiment.service import analyze_reviews

    predict, model = load_classifier()
    predicted = [analyze_reviews(1, [row["review"]], predict_batch=predict)["aspects"] for row in rows]
    report = {"model": model["name"], **score(rows, predicted)}
    RESULT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
