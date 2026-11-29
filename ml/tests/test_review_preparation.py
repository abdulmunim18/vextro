"""Tests for weak review labels, cleaning, and the product-grouped split."""

from __future__ import annotations

import pandas as pd
import pytest

from sentiment.prepare import (
    assign_product_split,
    build_prepared_reviews,
    clean_review_text,
    sentiment_label_from_rating,
)


def test_rating_labels_are_weak_and_explicit() -> None:
    assert sentiment_label_from_rating(1) == "negative"
    assert sentiment_label_from_rating(2) == "negative"
    assert sentiment_label_from_rating(3) == "neutral"
    assert sentiment_label_from_rating(4) == "positive"
    assert sentiment_label_from_rating(5) == "positive"
    with pytest.raises(ValueError):
        sentiment_label_from_rating(0)


def test_cleaning_keeps_sentiment_words_and_removes_html() -> None:
    assert clean_review_text("  Great\n\nphone!  ") == "Great phone!"
    assert clean_review_text("I do <sigh> not like it") == "I do <sigh> not like it"
    assert (
        clean_review_text('See <a href="http://example.com">this phone</a> now')
        == "See this phone now"
    )
    assert clean_review_text("Good &amp; cheap") == "Good & cheap"
    assert clean_review_text("<br>Not bad<br>") == "Not bad"
    assert clean_review_text("   ") is None


def test_duplicate_and_empty_reviews_are_removed() -> None:
    reviews = pd.DataFrame(
        [
            {
                "asin": "A",
                "name": "Ada",
                "rating": 5,
                "date": "January 2, 2019",
                "verified": True,
                "title": "Great",
                "body": "The phone works.",
                "helpfulVotes": 1,
            },
            {
                "asin": "A",
                "name": "Ada",
                "rating": 5,
                "date": "January 2, 2019",
                "verified": True,
                "title": "Great",
                "body": "The phone works.",
                "helpfulVotes": 4,
            },
            {
                "asin": "B",
                "name": "Bo",
                "rating": 1,
                "date": "January 3, 2019",
                "verified": False,
                "title": None,
                "body": "   ",
                "helpfulVotes": None,
            },
            {
                "asin": "B",
                "name": "Bo",
                "rating": 2,
                "date": "January 4, 2019",
                "verified": False,
                "title": "No",
                "body": None,
                "helpfulVotes": None,
            },
        ]
    )
    items = pd.DataFrame({"asin": ["A", "B"], "brand": ["Nokia", "Samsung"]})

    prepared = build_prepared_reviews(reviews, items)["clean"]

    assert prepared["source_row"].tolist() == [1, 4]
    assert prepared["sentiment_label"].tolist() == ["positive", "negative"]
    assert prepared["model_text"].iloc[1] == "No"
    assert prepared["brand"].tolist() == ["Nokia", "Samsung"]


def test_products_are_not_shared_between_splits() -> None:
    product_ids = pd.Series(
        [f"P{index // 8}" for index in range(80)]
    )
    assigned = assign_product_split(product_ids)
    frame = pd.DataFrame({"product_id": product_ids, "split": assigned})

    sets = [set(group["product_id"]) for _, group in frame.groupby("split")]
    assert set(frame["split"]) == {"train", "validation", "test"}
    assert set().union(*sets) == set(product_ids)
    assert sets[0].isdisjoint(sets[1])
    assert sets[0].isdisjoint(sets[2])
    assert sets[1].isdisjoint(sets[2])
