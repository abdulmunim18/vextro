"""Extractive summaries, complaint grounding, and ROUGE without a GPU."""

from __future__ import annotations

import pandas as pd
import pytest

from sentiment.summarize import (
    rouge_n,
    rouge_scores,
    select_sample_products,
    summarize_product,
    summarize_products,
    unsupported_content_words,
)


def _frame(rows: list[tuple[str, int, str, str, int]]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "product_id": product_id,
                "source_row": source_row,
                "sentiment_label": label,
                "model_text": text,
                "rating": rating,
                "brand": "Nokia",
            }
            for product_id, source_row, label, text, rating in rows
        ]
    )


def test_extractive_sentences_stay_inside_one_product() -> None:
    frame = _frame(
        [
            (
                "A",
                1,
                "positive",
                "The screen is bright and clear outdoors. Delivery was fast and careful.",
                5,
            ),
            (
                "A",
                2,
                "negative",
                "The screen cracked after one week. The delivery was late.",
                1,
            ),
        ]
    )
    result = summarize_product(frame)
    source = " ".join(frame["model_text"])
    for evidence in result["extractive_evidence"]:
        assert evidence["sentence"] in source
    assert "OTHER PRODUCT" not in result["extractive_summary"]
    assert result["evaluation"]["extractive_sentences_are_verbatim"] is True
    assert result["evaluation"]["extractive_rouge1_precision_against_source"] == 1.0
    assert result["evaluation"]["gold_reference"] is None
    assert result["abstractive_summary"] is None


def test_shared_wording_outranks_an_unrelated_sentence() -> None:
    frame = _frame(
        [
            ("A", 1, "positive", "The screen is bright and clear outdoors.", 5),
            ("A", 2, "positive", "The screen is bright in direct sunlight.", 5),
            ("A", 3, "positive", "The screen is bright at night too.", 4),
            ("A", 4, "neutral", "I kept the paper receipt in a drawer upstairs.", 3),
        ]
    )
    result = summarize_product(frame)
    scores = {
        item["sentence"]: item["score"] for item in result["extractive_evidence"]
    }
    receipt = "I kept the paper receipt in a drawer upstairs."
    screen_scores = [score for sentence, score in scores.items() if "screen is bright" in sentence]
    assert screen_scores
    assert receipt not in scores or scores[receipt] < min(screen_scores)
    assert result["extractive_method"] == "textrank_tfidf_cosine"


def test_short_review_is_kept_verbatim() -> None:
    frame = _frame([("A", 1, "positive", "Great phone.", 5)])
    result = summarize_product(frame)
    assert result["extractive_summary"] == "Great phone."
    assert result["extractive_method"] == "single_sentence"
    assert result["key_positive_points"] == []
    assert result["quality_complaints"] == []


def test_complaints_require_an_aspect_and_a_negative_cue() -> None:
    frame = _frame(
        [
            (
                "A",
                1,
                "positive",
                "The delivery was fast. The screen is sharp and clear.",
                5,
            ),
            (
                "A",
                2,
                "negative",
                "The delivery was not slow. The camera has slow motion video.",
                2,
            ),
            (
                "A",
                3,
                "negative",
                "The screen is terrible. The delivery was late. "
                "The battery stopped working after two months.",
                1,
            ),
            (
                "A",
                4,
                "negative",
                "The screen cracked after one week.",
                1,
            ),
        ]
    )
    result = summarize_product(frame)
    quality = result["quality_complaint_mentions"]
    shipping = result["shipping_complaint_mentions"]
    durability = result["durability_complaint_mentions"]
    assert [item["text"] for item in quality] == ["The screen is terrible."]
    assert [item["text"] for item in shipping] == ["The delivery was late."]
    assert "The battery stopped working after two months." in [
        item["text"] for item in durability
    ]
    assert "The screen cracked after one week." in [item["text"] for item in durability]
    assert "cracked" not in " ".join(item["text"] for item in quality)
    assert result["quality_complaints"] == []
    assert result["shipping_complaints"] == []


def test_repeated_complaint_is_marked_common() -> None:
    text = "The screen is terrible and the delivery was late."
    frame = _frame(
        [
            ("A", 1, "negative", text, 1),
            ("A", 2, "negative", text, 2),
        ]
    )
    result = summarize_product(frame)
    quality = result["quality_complaints"]
    shipping = result["shipping_complaints"]
    assert quality[0]["text"] == "The screen is terrible"
    assert quality[0]["support"] == 2
    assert quality[0]["common"] is True
    assert quality[0]["source_rows"] == [1, 2]
    assert shipping[0]["text"] == "the delivery was late."
    assert shipping[0]["support"] == 2
    for complaint in quality + shipping:
        assert complaint["text"] in text


def test_positive_points_use_repeated_terms_and_verbatim_sentences() -> None:
    frame = _frame(
        [
            ("A", 1, "positive", "The screen is bright outdoors today.", 5),
            ("A", 2, "positive", "The screen is bright at night too.", 4),
            ("A", 3, "negative", "I kept the receipt in a drawer.", 1),
        ]
    )
    result = summarize_product(frame)
    assert result["key_positive_points"]
    assert result["key_negative_points"] == []
    for point in result["positive_point_evidence"]:
        assert point["sentence"] in " ".join(frame["model_text"])
        assert point["review_count"] >= 2
        assert "drawer" not in point["sentence"]
        assert point["term"] in point["sentence"].casefold()
    assert "drawer" not in " ".join(result["key_positive_points"])


def test_opinion_counts_and_a_tie() -> None:
    frame = _frame(
        [
            ("A", 1, "positive", "The screen is bright outdoors today.", 5),
            ("A", 2, "negative", "The screen is terrible today.", 1),
        ]
    )
    opinion = summarize_product(frame)["general_opinion"]
    assert opinion["counts"] == {"positive": 1, "neutral": 0, "negative": 1}
    assert opinion["majority_rating_label"] == "tie"
    assert opinion["text"] == (
        "Of 2 English reviews, 1 has a 4 or 5 star rating, "
        "0 have 3 stars, and 1 has a 1 or 2 star rating."
    )
    assert opinion["mean_rating"] == 3.0


def test_two_products_are_rejected_and_catalog_calls_stay_separate() -> None:
    frame = _frame(
        [
            ("A", 1, "positive", "The screen is bright outdoors today.", 5),
            ("B", 2, "negative", "The parcel from the other listing was late.", 1),
        ]
    )
    with pytest.raises(ValueError, match="one product_id"):
        summarize_product(frame)
    seen: list[str] = []

    def abstractive(text: str) -> str:
        seen.append(text)
        return "A short recap of the handset."

    results = summarize_products(frame, ["A", "B"], abstractive=abstractive)
    assert "parcel" not in seen[0]
    assert "bright" not in seen[1]
    assert results[0]["product_id"] == "A"
    assert results[1]["product_id"] == "B"
    assert "recap" in results[0]["evaluation"]["summary_words_absent_from_reviews"]


def test_short_fragments_do_not_crowd_out_longer_sentences() -> None:
    frame = _frame(
        [
            ("A", 1, "positive", "It is battery life.", 5),
            ("A", 2, "negative", "Do not buy this.", 1),
            (
                "A",
                3,
                "positive",
                "The screen stays bright outdoors and the battery lasts through a work day.",
                5,
            ),
            (
                "A",
                4,
                "positive",
                "The screen stays bright outdoors and the battery lasts through the evening.",
                5,
            ),
        ]
    )
    summary = summarize_product(frame)["extractive_summary"]
    assert "It is battery life" not in summary
    assert "Do not buy this" not in summary
    assert "screen stays bright" in summary


def test_complaint_stays_inside_one_sentence() -> None:
    frame = _frame(
        [
            (
                "A",
                1,
                "negative",
                "The screen is terrible\nI kept the receipt in a drawer upstairs.",
                1,
            )
        ]
    )
    mentions = summarize_product(frame)["quality_complaint_mentions"]
    assert [item["text"] for item in mentions] == ["The screen is terrible"]
    assert "receipt" not in mentions[0]["text"]


def test_a_balanced_term_is_not_called_a_positive_point() -> None:
    shared = "The pixel screen is bright outdoors today."
    rows = [("A", index, "positive" if index <= 4 else "negative", shared, 5 if index <= 4 else 1) for index in range(1, 9)]
    rows.extend(
        [
            ("A", 9, "positive", "The charger is fast and small enough today.", 5),
            ("A", 10, "positive", "The charger is fast and easy to carry today.", 5),
        ]
    )
    evidence = summarize_product(_frame(rows))["positive_point_evidence"]
    terms = {point["term"] for point in evidence}
    assert "charger" in terms
    assert "screen" not in terms
    assert "bright" not in terms


def test_positive_example_skips_a_complaint_sentence() -> None:
    frame = _frame(
        [
            ("A", 1, "positive", "The battery lasts through a full day outside.", 5),
            ("A", 2, "positive", "The battery lasts through the evening easily.", 5),
            ("A", 3, "positive", "The battery is terrible and died quickly.", 4),
        ]
    )
    points = " ".join(summarize_product(frame)["key_positive_points"])
    assert "terrible" not in points
    assert "lasts" in points


def test_generation_packet_includes_a_repeated_complaint() -> None:
    frame = _frame(
        [
            ("A", 1, "positive", "The screen is bright and clear outdoors today.", 5),
            ("A", 2, "positive", "Battery endurance during long travel exceeded expectations.", 5),
            ("A", 3, "positive", "Camera colors look vivid in daylight photos.", 5),
            ("A", 4, "positive", "Audio through the speaker is loud enough indoors.", 4),
            ("A", 5, "negative", "The delivery was late.", 1),
            ("A", 6, "negative", "The delivery was late.", 1),
        ]
    )
    seen: list[str] = []

    def abstractive(text: str) -> str:
        seen.append(text)
        return "The screen is bright and the delivery was late."

    result = summarize_product(frame, abstractive=abstractive)
    assert result["shipping_complaints"][0]["support"] == 2
    assert "delivery was late" in seen[0].casefold()
    assert "Battery endurance" in result["extractive_summary"] or "screen is bright" in result["extractive_summary"]
    assert result["evaluation"]["summary_words_absent_from_reviews"] == []


def test_rouge_matches_a_hand_count() -> None:
    scores = rouge_scores("the battery died", "the battery lasted")
    assert scores["rouge1"] == {"precision": 0.666667, "recall": 0.666667, "f1": 0.666667}
    assert scores["rouge2"] == {"precision": 0.5, "recall": 0.5, "f1": 0.5}
    assert scores["rougeL"] == scores["rouge1"]
    assert rouge_n("alpha beta", "gamma delta", 1)["f1"] == 0.0
    assert unsupported_content_words("the battery died quickly", "the battery died") == [
        "quickly"
    ]


def test_sample_roles_do_not_reuse_a_product() -> None:
    rows = []
    source_row = 1
    for product_id, positives, negatives in (
        ("P1", 4, 2),
        ("P2", 1, 3),
        ("P3", 3, 0),
        ("P4", 1, 1),
    ):
        for _ in range(positives):
            rows.append(
                (product_id, source_row, "positive", "The screen is bright outdoors today.", 5)
            )
            source_row += 1
        for _ in range(negatives):
            rows.append(
                (
                    product_id,
                    source_row,
                    "negative",
                    "The screen is terrible today.",
                    1,
                )
            )
            source_row += 1
        if product_id == "P4":
            rows.append((product_id, source_row, "neutral", "I bought this on Tuesday morning.", 3))
            source_row += 1
    selected = select_sample_products(
        _frame(rows),
        midsize=(4, 10),
        small=(3, 5),
        short_min=3,
    )
    roles = {item["role"]: item["product_id"] for item in selected}
    assert roles["most_reviews"] == "P1"
    assert roles["highest_negative_share"] == "P2"
    assert roles["highest_positive_share"] == "P3"
    assert roles["fewest_reviews"] == "P4"
    assert len(set(roles.values())) == 4
