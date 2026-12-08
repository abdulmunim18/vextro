"""One product-level review analysis for module 6.5.

Preprocessing, overall sentiment, aspect sentiment, and both summaries run
on the reviews supplied for a single product id. The sentiment labels are
predictions from the caller-supplied classifier. Star ratings are not read.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

ML_ROOT = Path(__file__).resolve().parents[1]
LOCAL_DEPS = ML_ROOT.parent / ".pydeps"
if LOCAL_DEPS.exists() and str(LOCAL_DEPS) not in sys.path:
    sys.path.insert(0, str(LOCAL_DEPS))

import pandas as pd

from sentiment.aspects import (
    ASPECTS,
    NOT_MENTIONED,
    evidence_clauses,
    split_aspect_clauses,
)
from sentiment.prepare import clean_review_text
from sentiment.summarize import summarize_product

BERT_RESULTS_PATH = ML_ROOT / "artifacts" / "sentiment_bert" / "results.json"
SUMMARY_EVALUATION_PATH = ML_ROOT / "artifacts" / "sentiment_summary" / "evaluation.json"

MAX_REVIEWS = 1000
MAX_REVIEW_CHARACTERS = 10_000
PREDICTION_BATCH_SIZE = 16
PERCENTAGE_LABELS = ("positive", "negative", "neutral")
MAX_ASPECT_EVIDENCE = 5

LIMITATIONS = (
    "overall_sentiment and percentages count predictions for the supplied reviews.",
    "Aspect sentiment classifies only clauses that mention quality, shipping, or durability. An aspect that is absent is not_mentioned.",
    "Aspect words are matched in English and Roman Urdu. There is no labelled aspect test set, so this response has no aspect accuracy.",
    "The summary is built only from the reviews in this request.",
    "The abstractive summarizer reads at most 512 tokens of the evidence packet.",
    "product_id is the id supplied by the caller. This call does not query the product database.",
)


class ReviewNlpError(ValueError):
    """The supplied reviews cannot be analyzed."""


PredictionBatch = Callable[[Sequence[str]], Sequence[Mapping[str, object]]]
AbstractiveSummary = Callable[[str], str]


def analyze_reviews(
    product_id: int,
    reviews: Sequence[str],
    *,
    predict_batch: PredictionBatch,
    abstractive: AbstractiveSummary | None = None,
    batch_size: int = PREDICTION_BATCH_SIZE,
) -> dict[str, object]:
    """Return the VEXTRO review contract for one product's own reviews."""

    identifier = _product_id(product_id)
    cleaned = _prepare_texts(reviews)
    predictions = _predict_all(predict_batch, cleaned, batch_size)
    counts = _count_labels(predictions)
    overall, rule = _choose_label(predictions)
    aspects = _aspects(cleaned, predict_batch, batch_size)
    summary = _summarize(identifier, cleaned, predictions, abstractive)
    abstractive_summary = summary["abstractive_summary"]
    extractive_summary = str(summary["extractive_summary"])
    if isinstance(abstractive_summary, str) and abstractive_summary.strip():
        summary_text = abstractive_summary
        summary_source = "abstractive"
    else:
        summary_text = extractive_summary
        summary_source = "extractive"
    return {
        "product_id": identifier,
        "overall_sentiment": overall,
        "overall_sentiment_rule": rule,
        "percentages": integer_percentages(counts),
        "prediction_counts": counts,
        "aspects": {
            aspect: str(aspects[aspect]["sentiment"])
            for aspect in ASPECTS
        },
        "aspects_detail": aspects,
        "summary": summary_text,
        "summary_source": summary_source,
        "extractive_summary": extractive_summary,
        "abstractive_summary": abstractive_summary if summary_source == "abstractive" else None,
        "summary_points": {
            "key_positive_points": summary["key_positive_points"],
            "key_negative_points": summary["key_negative_points"],
            "quality_complaints": summary["quality_complaints"],
            "shipping_complaints": summary["shipping_complaints"],
            "durability_complaints": summary["durability_complaints"],
        },
        "review_count": len(cleaned),
        "limitations": list(LIMITATIONS),
    }


def integer_percentages(counts: Mapping[str, int]) -> dict[str, int]:
    """Turn prediction counts into integers that sum to 100.

    Each class is floored. The leftover points go to the largest fractional
    parts. Equal fractions use the order positive, negative, neutral.
    """

    total = sum(int(counts[label]) for label in PERCENTAGE_LABELS)
    if total <= 0:
        raise ReviewNlpError("Percentages require at least one prediction.")
    exact = {
        label: int(counts[label]) * 100 / total
        for label in PERCENTAGE_LABELS
    }
    floors = {label: int(exact[label]) for label in PERCENTAGE_LABELS}
    remainder = 100 - sum(floors.values())
    ranked = sorted(
        PERCENTAGE_LABELS,
        key=lambda label: (
            -(exact[label] - floors[label]),
            PERCENTAGE_LABELS.index(label),
        ),
    )
    adjusted = dict(floors)
    for index in range(remainder):
        adjusted[ranked[index]] += 1
    return adjusted


def load_saved_evaluation() -> dict[str, object]:
    """Read the measured sentiment and summary evaluations. Do not recompute them."""

    if not BERT_RESULTS_PATH.exists():
        raise ReviewNlpError(f"Missing sentiment evaluation: {BERT_RESULTS_PATH}.")
    if not SUMMARY_EVALUATION_PATH.exists():
        raise ReviewNlpError(f"Missing summary evaluation: {SUMMARY_EVALUATION_PATH}.")
    bert = json.loads(BERT_RESULTS_PATH.read_text(encoding="utf-8"))
    summary = json.loads(SUMMARY_EVALUATION_PATH.read_text(encoding="utf-8"))
    fine_tuned = bert["fine_tuned_best_checkpoint"]
    return {
        "sentiment_test": {
            "accuracy": fine_tuned["accuracy"],
            "precision_macro": fine_tuned["precision_macro"],
            "recall_macro": fine_tuned["recall_macro"],
            "f1_macro": fine_tuned["f1_macro"],
            "precision_per_class": fine_tuned["precision_per_class"],
            "recall_per_class": fine_tuned["recall_per_class"],
            "f1_per_class": fine_tuned["f1_per_class"],
            "support": fine_tuned["support"],
            "confusion_matrix": fine_tuned["confusion_matrix"],
            "confusion_matrix_labels": fine_tuned["confusion_matrix_labels"],
            "loss": fine_tuned["loss"],
        },
        "majority_baseline": {
            "accuracy": bert["majority_class_baseline"]["accuracy"],
            "precision_macro": bert["majority_class_baseline"]["precision_macro"],
            "recall_macro": bert["majority_class_baseline"]["recall_macro"],
            "f1_macro": bert["majority_class_baseline"]["f1_macro"],
        },
        "untrained_head": {
            "accuracy": bert["pretrained_encoder_untrained_head"]["accuracy"],
            "f1_macro": bert["pretrained_encoder_untrained_head"]["f1_macro"],
        },
        "aspect": {
            "supervised_accuracy": None,
            "reason": (
                "The prepared reviews have star labels only. "
                "No aspect accuracy is available."
            ),
        },
        "summarization": summary,
        "note": bert["note"],
    }


def _product_id(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ReviewNlpError("product_id must be a positive integer.")
    return value


def _prepare_texts(reviews: Sequence[str]) -> list[str]:
    if isinstance(reviews, str) or not isinstance(reviews, Sequence):
        raise ReviewNlpError("reviews must be a list of review texts.")
    if len(reviews) == 0:
        raise ReviewNlpError("No reviews were supplied.")
    if len(reviews) > MAX_REVIEWS:
        raise ReviewNlpError(f"A request can include at most {MAX_REVIEWS} reviews.")
    cleaned: list[str] = []
    for index, review in enumerate(reviews, start=1):
        if not isinstance(review, str):
            raise ReviewNlpError(f"Review {index} must be a string.")
        if len(review) > MAX_REVIEW_CHARACTERS:
            raise ReviewNlpError(
                f"Review {index} exceeds {MAX_REVIEW_CHARACTERS} characters."
            )
        text = clean_review_text(review)
        if text is None or not text.strip():
            raise ReviewNlpError(f"Review {index} has no text after preprocessing.")
        cleaned.append(text)
    return cleaned


def _predict_all(
    predict_batch: PredictionBatch,
    texts: Sequence[str],
    batch_size: int,
) -> list[dict[str, float | str]]:
    if batch_size < 1:
        raise ReviewNlpError("batch_size must be at least 1.")
    return [_as_prediction(item) for item in _batched(predict_batch, texts, batch_size)]


def _batched(
    predict_batch: PredictionBatch,
    texts: Sequence[str],
    batch_size: int,
) -> list[Mapping[str, object]]:
    if not texts:
        return []
    outputs: list[Mapping[str, object]] = []
    for start in range(0, len(texts), batch_size):
        chunk = list(texts[start : start + batch_size])
        predicted = list(predict_batch(chunk))
        if len(predicted) != len(chunk):
            raise ReviewNlpError(
                "The sentiment model returned a different number of predictions than texts."
            )
        outputs.extend(predicted)
    return outputs


def _as_prediction(value: Mapping[str, object]) -> dict[str, float | str]:
    label = str(value["predicted_sentiment"])
    if label not in PERCENTAGE_LABELS:
        raise ReviewNlpError(f"Unexpected sentiment label: {label}.")
    prediction: dict[str, float | str] = {"predicted_sentiment": label}
    for name in PERCENTAGE_LABELS:
        prediction[f"{name}_probability"] = float(value[f"{name}_probability"])
    return prediction


def _count_labels(predictions: Sequence[Mapping[str, float | str]]) -> dict[str, int]:
    counts = {label: 0 for label in PERCENTAGE_LABELS}
    for prediction in predictions:
        counts[str(prediction["predicted_sentiment"])] += 1
    return counts


def _choose_label(
    predictions: Sequence[Mapping[str, float | str]],
) -> tuple[str, str]:
    counts = _count_labels(predictions)
    top = max(counts.values())
    leaders = [label for label in PERCENTAGE_LABELS if counts[label] == top]
    if len(leaders) == 1:
        return leaders[0], "majority_count"
    return "mixed", "no_majority"


def _aspects(
    texts: Sequence[str],
    predict_batch: PredictionBatch,
    batch_size: int,
) -> dict[str, dict[str, object]]:
    per_review: list[dict[str, str]] = []
    needed: list[str] = []
    for text in texts:
        clauses = split_aspect_clauses(text)
        row: dict[str, str] = {}
        for aspect in ASPECTS:
            evidence = evidence_clauses(aspect, clauses)
            if not evidence:
                continue
            joined = " ".join(evidence)
            row[aspect] = joined
            needed.append(joined)
        per_review.append(row)
    unique = list(dict.fromkeys(needed))
    predicted = _predict_all(predict_batch, unique, batch_size)
    by_text = dict(zip(unique, predicted, strict=True))
    details: dict[str, dict[str, object]] = {}
    for aspect in ASPECTS:
        aspect_predictions = [
            by_text[row[aspect]]
            for row in per_review
            if aspect in row
        ]
        if not aspect_predictions:
            details[aspect] = {
                "sentiment": NOT_MENTIONED,
                "support": 0,
                "confidence": None,
                "counts": {label: 0 for label in PERCENTAGE_LABELS},
                "evidence": [],
            }
            continue
        sentiment, _rule = _choose_label(aspect_predictions)
        if sentiment == "mixed":
            confidence = None
        else:
            agreed = [
                item
                for item in aspect_predictions
                if item["predicted_sentiment"] == sentiment
            ]
            confidence = round(
                sum(float(item[f"{sentiment}_probability"]) for item in agreed)
                / len(agreed),
                4,
            )
        # Quote clauses that agree with the aspect's label first; copies once.
        quotes = list(dict.fromkeys(row[aspect] for row in per_review if aspect in row))
        quotes.sort(key=lambda quote: by_text[quote]["predicted_sentiment"] != sentiment)
        details[aspect] = {
            "sentiment": sentiment,
            "support": len(aspect_predictions),
            "confidence": confidence,
            "counts": _count_labels(aspect_predictions),
            "evidence": quotes[:MAX_ASPECT_EVIDENCE],
        }
    return details


def _summarize(
    product_id: int,
    texts: Sequence[str],
    predictions: Sequence[Mapping[str, float | str]],
    abstractive: AbstractiveSummary | None,
) -> dict[str, object]:
    frame = pd.DataFrame(
        {
            "product_id": [str(product_id)] * len(texts),
            "source_row": list(range(1, len(texts) + 1)),
            "model_text": list(texts),
            "sentiment_label": [
                str(prediction["predicted_sentiment"]) for prediction in predictions
            ],
        }
    )
    return summarize_product(frame, abstractive=abstractive)
