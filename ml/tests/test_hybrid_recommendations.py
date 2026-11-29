"""Hybrid scores, validation weighting, and catalog eligibility."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from personalization.collaborative import ItemNeighborhood
from personalization.content import ContentIndex
from personalization.hybrid import (
    HybridRecommender,
    as_reviews,
    choose_configuration,
    combine_scores,
    normalize_scores,
)
from personalization.prepare import PersonalizationDataError
from personalization.ratings_data import chronological_splits


def _products() -> pd.DataFrame:
    rows = []
    for product_id, name, description, available, price in (
        ("rose1", "Rose lotion", "rose floral lotion", True, 12),
        ("rose2", "Rose cream", "rose floral cream", True, 14),
        ("mint1", "Mint soap", "mint cooling soap", True, 8),
        ("rose3", "Rose oil", "rose floral oil", False, 10),
        ("rose4", "Rose sample", "rose floral sample", True, 0),
    ):
        rows.append(
            {
                "product_id": product_id,
                "product_name": name,
                "description": description,
                "brand": "Rose" if product_id.startswith("rose") else "Mint",
                "category": "Skin",
                "is_available": available,
                "price": price,
            }
        )
    rows.append(rows[0].copy())
    return pd.DataFrame(rows)


def _ratings() -> pd.DataFrame:
    rows = []
    pairs = {
        "u1": [("rose1", 5)],
        "u2": [("rose1", 5), ("rose2", 5)],
        "u3": [("rose1", 5), ("rose2", 4)],
        "u4": [("mint1", 5)],
        "u5": [("mint1", 4), ("rose2", 5)],
    }
    for user, ratings in pairs.items():
        for index, (product_id, rating) in enumerate(ratings):
            rows.append(
                {
                    "user_id": user,
                    "product_id": product_id,
                    "rating": rating,
                    "timestamp": pd.Timestamp("2024-01-01", tz="UTC")
                    + pd.Timedelta(days=int(index)),
                }
            )
    return pd.DataFrame(rows)


def _recommender(alpha: float = 0.5) -> HybridRecommender:
    content = ContentIndex(_products())
    content.fit(build_neighbors=False)
    collaborative = ItemNeighborhood(neighbors=2).fit(_ratings())
    return HybridRecommender(
        content,
        collaborative,
        alpha=alpha,
        normalization="rating_scale",
    )


def test_rating_scale_maps_stars_and_clips_cosine() -> None:
    content = np.array([1.4, -0.2, np.nan])
    collaborative = np.array([1.0, 5.0, 3.0])
    scaled_content, scaled_collaborative = normalize_scores(content, collaborative, "rating_scale")
    assert scaled_content[0] == 1
    assert scaled_content[1] == 0
    assert np.isnan(scaled_content[2])
    assert scaled_collaborative.tolist() == [0, 1, 0.5]


def test_a_missing_model_score_contributes_nothing() -> None:
    hybrid = combine_scores(np.array([1.0, np.nan]), np.array([np.nan, 1.0]), 0.25)
    assert hybrid.tolist() == [0.25, 0.75]


def test_alpha_must_stay_between_zero_and_one() -> None:
    with pytest.raises(PersonalizationDataError):
        _recommender(1.5)


def test_validation_prefers_the_rating_scale_inside_the_tolerance() -> None:
    selected = choose_configuration(
        [
            {"normalization": "user_rank", "alpha": 0.2, "hit_rate": 0.50},
            {"normalization": "rating_scale", "alpha": 0.4, "hit_rate": 0.495},
            {"normalization": "rating_scale", "alpha": 0.1, "hit_rate": 0.495},
        ]
    )
    assert selected["normalization"] == "rating_scale"
    assert selected["alpha"] == 0.1


def test_validation_keeps_a_clearly_better_rank_scale() -> None:
    selected = choose_configuration(
        [
            {"normalization": "user_rank", "alpha": 0.3, "hit_rate": 0.50},
            {"normalization": "rating_scale", "alpha": 0.3, "hit_rate": 0.40},
        ]
    )
    assert selected["normalization"] == "user_rank"
    assert selected["alpha"] == 0.3


def test_the_second_latest_rating_is_validation() -> None:
    rows = []
    sequence = [("rose1", 5), ("mint1", 4), ("rose2", 5)]
    for index, (product_id, rating) in enumerate(sequence):
        rows.append(
            {
                "user_id": "u1",
                "product_id": product_id,
                "rating": rating,
                "timestamp": pd.Timestamp("2024-01-01", tz="UTC") + pd.Timedelta(days=int(index)),
            }
        )
    rows.append(
        {
            "user_id": "u4",
            "product_id": "mint1",
            "rating": 5,
            "timestamp": pd.Timestamp("2024-01-01", tz="UTC"),
        }
    )
    train, validation, test = chronological_splits(pd.DataFrame(rows))
    assert test.loc[test["user_id"].eq("u1"), "product_id"].iloc[0] == "rose2"
    assert validation.loc[validation["user_id"].eq("u1"), "product_id"].iloc[0] == "mint1"
    assert set(train.loc[train["user_id"].eq("u1"), "product_id"]) == {"rose1"}
    assert "u4" not in set(validation["user_id"])
    assert "u4" not in set(test["user_id"])
    assert set(train.loc[train["user_id"].eq("u4"), "product_id"]) == {"mint1"}


def test_hybrid_recommendations_are_unique_and_eligible() -> None:
    result = _recommender(0.5).recommend("u1", _products(), as_reviews(_ratings()), limit=5)
    identifiers = [item["product_id"] for item in result["recommendations"]]
    assert result["cold_start"] is False
    assert identifiers
    assert len(identifiers) == len(set(identifiers))
    assert "rose1" not in identifiers
    assert "rose3" not in identifiers
    assert "rose4" not in identifiers
    for item in result["recommendations"]:
        reason = str(item["reason"]).lower()
        assert "budget" not in reason
        assert "purchased" not in reason
        assert "rose lotion" in reason or "average rating" in reason


def test_a_user_with_no_ratings_gets_nothing() -> None:
    result = _recommender(0.5).recommend("new-user", _products(), as_reviews(_ratings().iloc[0:0]))
    assert result["profile_status"] == "no_interactions"
    assert result["cold_start"] is True
    assert result["recommendations"] == []
