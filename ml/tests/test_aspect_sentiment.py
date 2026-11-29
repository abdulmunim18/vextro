"""Aspect clause tests and live checks against the fine-tuned review model."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sentiment.aspects import (
    ASPECTS,
    CONFIDENCE_NOTE,
    analyze_aspects,
    evidence_clauses,
    split_aspect_clauses,
)
from sentiment.bert_sentiment import ARTIFACT_DIR, predict_sentiment
import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

MIXED = (
    "The phone looks amazing and has a beautiful display, "
    "but the delivery was late and the battery stopped working after two months."
)
CASES = {
    "all_positive": (
        "The display is sharp, delivery was fast, and it still works after a year."
    ),
    "all_negative": (
        "The screen is terrible, shipping was slow, and it broke after a week."
    ),
    "mixed": MIXED,
    "shipping_only": "The package arrived late.",
    "no_aspect": "I bought this on Tuesday.",
    "very_short": "Late delivery.",
    "long": (
        "I ordered the handset on a Monday after comparing two listings. "
        "The box included a charger and a short manual. "
        "Setup took a few minutes and the menus were familiar. "
        "Nothing in the first week changed my view of the purchase. "
        "The delivery was late. "
        "I kept the receipt in a drawer."
    ),
}


def _classify(text: str) -> dict[str, object]:
    lowered = text.lower()
    if any(word in lowered for word in ("late", "terrible", "broke", "stopped working", "slow")):
        return {
            "predicted_sentiment": "negative",
            "negative_probability": 0.8,
            "neutral_probability": 0.1,
            "positive_probability": 0.1,
        }
    return {
        "predicted_sentiment": "positive",
        "negative_probability": 0.1,
        "neutral_probability": 0.1,
        "positive_probability": 0.8,
    }


def test_mixed_review_keeps_separate_aspect_evidence() -> None:
    result = analyze_aspects(MIXED, _classify)

    assert result["quality"]["sentiment"] == "positive"
    assert result["quality"]["evidence"] == [
        "The phone looks amazing and has a beautiful display"
    ]
    assert result["shipping"]["sentiment"] == "negative"
    assert result["shipping"]["evidence"] == ["the delivery was late"]
    assert result["durability"]["sentiment"] == "negative"
    assert result["durability"]["evidence"] == [
        "the battery stopped working after two months."
    ]
    assert result["quality"]["confidence"] == pytest.approx(0.8)
    assert result["shipping"]["confidence"] == pytest.approx(0.8)


def test_missing_aspects_are_not_inferred() -> None:
    shipping_only = analyze_aspects(CASES["shipping_only"], _classify)
    absent = analyze_aspects(CASES["no_aspect"], _classify)
    blank = analyze_aspects("   ", _classify)

    assert shipping_only["shipping"]["sentiment"] == "negative"
    assert shipping_only["quality"]["sentiment"] == "not_mentioned"
    assert shipping_only["durability"]["sentiment"] == "not_mentioned"
    assert shipping_only["quality"]["confidence"] is None
    for aspect in ASPECTS:
        assert absent[aspect]["sentiment"] == "not_mentioned"
        assert absent[aspect]["confidence"] is None
        assert blank[aspect]["sentiment"] == "not_mentioned"


def test_short_and_long_reviews_use_only_the_matching_clause() -> None:
    short = analyze_aspects(CASES["very_short"], _classify)
    long = analyze_aspects(CASES["long"], _classify)

    assert short["shipping"]["evidence"] == ["Late delivery."]
    assert short["quality"]["sentiment"] == "not_mentioned"
    assert long["shipping"]["evidence"] == ["The delivery was late."]
    assert "receipt" not in " ".join(long["shipping"]["evidence"])
    assert long["quality"]["sentiment"] == "not_mentioned"
    assert long["durability"]["sentiment"] == "not_mentioned"


def test_a_failure_cue_is_durability_rather_than_quality() -> None:
    clauses = split_aspect_clauses("The screen broke after a week.")

    assert evidence_clauses("durability", clauses) == ["The screen broke after a week."]
    assert evidence_clauses("quality", clauses) == []


def test_fine_tuned_model_scores_each_aspect_separately() -> None:
    model_dir = ARTIFACT_DIR / "fine_tuned"
    if not model_dir.exists():
        pytest.skip("Fine-tuned review model is not saved.")

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    tokenizer = AutoTokenizer.from_pretrained(model_dir)
    model = AutoModelForSequenceClassification.from_pretrained(model_dir).to(device)
    model.eval()

    def classify(text: str) -> dict[str, object]:
        return predict_sentiment(text, model, tokenizer, device)

    outputs = {name: analyze_aspects(text, classify) for name, text in CASES.items()}
    destination = ARTIFACT_DIR.parent / "sentiment_aspect" / "sample_outputs.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(
            {
                "method": "clause_lexicon_plus_fine_tuned_overall_bert",
                "supervised_aspect_accuracy": None,
                "reason": (
                    "The cell-phone review file has overall star labels only. "
                    "No aspect accuracy is computed."
                ),
                "confidence": CONFIDENCE_NOTE,
                "cases": outputs,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    mixed = outputs["mixed"]
    assert mixed["quality"]["sentiment"] == "positive"
    assert mixed["shipping"]["sentiment"] == "neutral"
    assert mixed["durability"]["sentiment"] == "negative"
    assert mixed["quality"]["evidence"] != mixed["shipping"]["evidence"]
    assert outputs["no_aspect"]["quality"]["sentiment"] == "not_mentioned"
    assert outputs["shipping_only"]["quality"]["confidence"] is None
    assert outputs["shipping_only"]["shipping"]["sentiment"] == "negative"
    assert outputs["long"]["quality"]["sentiment"] == "not_mentioned"
    assert outputs["very_short"]["shipping"]["sentiment"] == "negative"
    for aspect in ASPECTS:
        confidence = outputs["all_negative"][aspect]["confidence"]
        assert confidence is not None
        assert 0.0 <= float(confidence) <= 1.0
