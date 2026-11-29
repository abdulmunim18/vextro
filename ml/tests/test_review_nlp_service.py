"""Integrated review analysis without loading the saved neural models."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

BACKEND_ROOT = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.schemas.review_nlp import (
    ProductReviewInsightResponse,
    ReviewNlpRequest,
    ReviewNlpResponse,
    SentimentPercentages,
)
from sentiment.prepare import clean_review_text
from sentiment.service import (
    PERCENTAGE_LABELS,
    ReviewNlpError,
    analyze_reviews,
    integer_percentages,
    load_saved_evaluation,
)

MIXED = (
    "The phone looks amazing and has a beautiful display, "
    "but the delivery was late and the battery stopped working after two months."
)
SHARP = "The screen is sharp and delivery was fast."
LATE = "The package arrived late."


def _prediction(label: str, probability: float = 0.8) -> dict[str, float | str]:
    others = [name for name in PERCENTAGE_LABELS if name != label]
    remainder = (1.0 - probability) / 2
    values = {label: probability, others[0]: remainder, others[1]: remainder}
    return {
        "predicted_sentiment": label,
        "positive_probability": values["positive"],
        "negative_probability": values["negative"],
        "neutral_probability": values["neutral"],
    }


def _predict(texts: list[str]) -> list[dict[str, float | str]]:
    output = []
    for text in texts:
        if text == MIXED:
            output.append(_prediction("positive", 0.7))
        elif text == SHARP:
            output.append(_prediction("negative", 0.75))
        elif text == LATE:
            output.append(_prediction("negative", 0.66))
        elif any(word in text.lower() for word in ("late", "stopped")):
            output.append(_prediction("negative", 0.86))
        elif any(word in text.lower() for word in ("amazing", "sharp", "fast")):
            output.append(_prediction("positive", 0.91))
        else:
            raise AssertionError(f"Unexpected text: {text}")
    return output


def _analyze(abstractive=None):
    return analyze_reviews(
        101,
        [MIXED, SHARP, LATE],
        predict_batch=_predict,
        abstractive=abstractive,
        batch_size=2,
    )


def test_percentages_use_prediction_counts_and_sum_to_100() -> None:
    assert integer_percentages({"positive": 1, "negative": 2, "neutral": 0}) == {
        "positive": 33,
        "negative": 67,
        "neutral": 0,
    }
    tied = integer_percentages({"positive": 1, "negative": 1, "neutral": 1})
    assert tied == {"positive": 34, "negative": 33, "neutral": 33}
    assert sum(tied.values()) == 100


def test_overall_sentiment_and_aspects_follow_the_predictions() -> None:
    seen: list[str] = []

    def abstractive(text: str) -> str:
        seen.append(text)
        return "Delivery and battery problems appear alongside a sharp screen."

    result = _analyze(abstractive)
    assert result["overall_sentiment"] == "negative"
    assert result["overall_sentiment_rule"] == "majority_count"
    assert result["percentages"] == {"positive": 33, "negative": 67, "neutral": 0}
    assert result["prediction_counts"] == {"positive": 1, "negative": 2, "neutral": 0}
    assert result["aspects"] == {
        "quality": "positive",
        "shipping": "negative",
        "durability": "negative",
    }
    assert result["aspects_detail"]["quality"]["support"] == 2
    assert result["aspects_detail"]["durability"]["support"] == 1
    assert result["summary"] == (
        "Delivery and battery problems appear alongside a sharp screen."
    )
    assert result["summary_source"] == "abstractive"
    assert LATE.casefold() in seen[0].casefold() or "delivery was late" in seen[0].casefold()
    assert "unrelated catalog item" not in seen[0]
    validated = ReviewNlpResponse.model_validate(result)
    assert validated.product_id == 101
    assert validated.percentages.positive + validated.percentages.negative + validated.percentages.neutral == 100


def test_a_missing_aspect_stays_not_mentioned() -> None:
    result = analyze_reviews(
        7,
        ["The package arrived late."],
        predict_batch=_predict,
    )
    assert result["aspects"]["shipping"] == "negative"
    assert result["aspects"]["quality"] == "not_mentioned"
    assert result["aspects"]["durability"] == "not_mentioned"
    assert result["aspects_detail"]["quality"]["confidence"] is None
    assert result["summary_source"] == "extractive"
    assert result["abstractive_summary"] is None
    assert "arrived late" in result["summary"].lower()


def test_a_count_tie_is_mixed() -> None:
    def predict(texts: list[str]) -> list[dict[str, float | str]]:
        scripted = {
            "The screen is sharp and clear.": _prediction("positive", 0.55),
            "The delivery was late today.": _prediction("negative", 0.9),
        }
        return [scripted.get(text, _prediction("neutral", 0.6)) for text in texts]

    result = analyze_reviews(
        4,
        ["The screen is sharp and clear.", "The delivery was late today."],
        predict_batch=predict,
    )
    assert result["overall_sentiment"] == "mixed"
    assert result["overall_sentiment_rule"] == "no_majority"
    assert result["prediction_counts"]["positive"] == result["prediction_counts"]["negative"]


def test_preprocessing_removes_html_before_prediction() -> None:
    seen: list[str] = []

    def predict(texts: list[str]) -> list[dict[str, float | str]]:
        seen.extend(texts)
        return [_prediction("positive") for _text in texts]

    analyze_reviews(
        5,
        ["<p>The screen is sharp and delivery was fast.</p>"],
        predict_batch=predict,
    )
    assert seen[0] == "The screen is sharp and delivery was fast."
    assert "<p>" not in seen[0]


def test_empty_invalid_and_oversized_requests_are_rejected() -> None:
    with pytest.raises(ReviewNlpError, match="No reviews"):
        analyze_reviews(1, [], predict_batch=_predict)
    with pytest.raises(ReviewNlpError, match="positive integer"):
        analyze_reviews(0, [SHARP], predict_batch=_predict)
    with pytest.raises(ReviewNlpError, match="positive integer"):
        analyze_reviews(True, [SHARP], predict_batch=_predict)
    with pytest.raises(ReviewNlpError, match="no text"):
        analyze_reviews(1, ["<br>"], predict_batch=_predict)
    with pytest.raises(ReviewNlpError, match="10000"):
        analyze_reviews(1, ["a" * 10_001], predict_batch=_predict)
    with pytest.raises(ReviewNlpError, match="1000"):
        analyze_reviews(1, ["The screen is sharp."] * 1001, predict_batch=_predict)


def test_saved_evaluation_is_read_and_aspect_accuracy_is_absent() -> None:
    report = load_saved_evaluation()
    matrix = report["sentiment_test"]["confusion_matrix"]
    assert len(matrix) == 3
    assert all(len(row) == 3 for row in matrix)
    assert report["sentiment_test"]["confusion_matrix_labels"] == [
        "negative",
        "neutral",
        "positive",
    ]
    assert report["sentiment_test"]["accuracy"] == pytest.approx(0.9056231502795133)
    assert report["aspect"]["supervised_accuracy"] is None
    assert report["summarization"]["gold_reference"] is None
    assert "rouge1" in report["summarization"]["mean_rouge_against_extractive"]


def test_product_page_insight_can_describe_missing_reviews() -> None:
    payload = ProductReviewInsightResponse(
        product_id=101,
        status="no_reviews",
        review_count=0,
        message="This product has no stored review text to analyze.",
        insight=None,
    )
    assert payload.status == "no_reviews"
    assert payload.insight is None


def test_response_schema_rejects_inconsistent_percentages() -> None:
    with pytest.raises(ValidationError):
        SentimentPercentages(positive=70, negative=20, neutral=20)
    with pytest.raises(ValidationError):
        ReviewNlpRequest(product_id=0, reviews=["The screen is sharp."])
    with pytest.raises(ValidationError):
        ReviewNlpRequest(product_id=101, reviews=[])
    request = ReviewNlpRequest(product_id=101, reviews=[MIXED])
    assert request.reviews == [MIXED]
    assert clean_review_text(MIXED) == MIXED
