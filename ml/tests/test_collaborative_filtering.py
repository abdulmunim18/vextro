"""Collaborative filtering on a labeled fixture and the rating-table rules."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from personalization.collaborative import (
    ExplicitFactorizer,
    ItemNeighborhood,
    PopularityBaseline,
    UserNeighborhood,
    evaluate_rating_predictions,
    interaction_sample,
    load_collaborative_model,
    recommend_for_user,
    save_collaborative_model,
)
from personalization.ratings_data import (
    catalog_from_metadata,
    chronological_holdout,
    explode_reviewer_rows,
)


def _ratings() -> pd.DataFrame:
    rows = []
    for user, scores in {
        "u1": {"a1": 5, "a2": 5},
        "u2": {"a1": 5, "a2": 5, "a3": 5},
        "u3": {"a1": 5, "a2": 4, "a3": 5},
        "u4": {"b1": 5, "b2": 5},
        "u5": {"b1": 5, "b2": 4},
    }.items():
        for index, (product, rating) in enumerate(scores.items()):
            rows.append(
                {
                    "user_id": user,
                    "product_id": product,
                    "rating": rating,
                    "timestamp": pd.Timestamp("2024-01-01", tz="UTC") + pd.Timedelta(days=int(index)),
                }
            )
    return pd.DataFrame(rows)


def _products() -> pd.DataFrame:
    rows = []
    for product, name in {
        "a1": "Alpha cream",
        "a2": "Alpha lotion",
        "a3": "Alpha serum",
        "b1": "Beta soap",
        "b2": "Beta wash",
        "hidden": "Hidden oil",
        "free": "Free sample",
    }.items():
        rows.append(
            {
                "product_id": product,
                "product_name": name,
                "brand": "Alpha" if product.startswith("a") else "Beta",
                "is_available": product != "hidden",
                "price": 0 if product == "free" else 10,
            }
        )
    return pd.DataFrame(rows)


def test_exploded_ratings_use_reviewer_ids_and_not_display_names() -> None:
    frame = pd.DataFrame(
        [
            {
                "reviewerID": "U1",
                "reviewerName": "Natalie",
                "asin": np.array(["p1", "p1"]),
                "overall": np.array([4, 5]),
                "reviewTime": np.array(["2024-01-01", "2024-02-01"], dtype="datetime64[ns]"),
            }
        ]
    )
    ratings = explode_reviewer_rows(frame, "public_test")
    assert list(ratings["user_id"]) == ["U1"]
    assert ratings.iloc[0]["rating"] == 5
    assert "Natalie" not in set(ratings["user_id"])
    assert int(ratings.shape[0]) == 1


def test_product_titles_unescape_html() -> None:
    catalog = catalog_from_metadata(
        pd.DataFrame([{"asin": "p1", "title": "Crabtree &amp; Evelyn", "main_cat": "Beauty"}]),
        "public_test",
    )
    assert catalog.iloc[0]["product_name"] == "Crabtree & Evelyn"


def test_the_latest_rating_is_held_out() -> None:
    ratings = _ratings()
    train, test = chronological_holdout(ratings)
    assert set(test["user_id"]) == {"u1", "u2", "u3", "u4", "u5"}
    held = test.loc[test["user_id"].eq("u2"), "product_id"].iloc[0]
    assert held == "a3"
    assert "a3" not in set(train.loc[train["user_id"].eq("u2"), "product_id"])


def test_missing_ratings_are_not_stored() -> None:
    model = ItemNeighborhood(neighbors=2).fit(_ratings())
    assert model._raw is not None
    assert model._raw.nnz == len(_ratings())
    assert set(np.unique(model._raw.data)) <= {4, 5}


def test_item_neighbors_recommend_the_unrated_item_in_the_same_group() -> None:
    model = ItemNeighborhood(neighbors=3).fit(_ratings())
    result = recommend_for_user(model, "u1", _products(), _ratings())
    identifiers = [item["product_id"] for item in result["recommendations"]]
    assert result["cold_start"] is False
    assert identifiers[0] == "a3"
    assert "a1" not in identifiers
    assert "a2" not in identifiers
    assert "hidden" not in identifiers
    assert "free" not in identifiers
    assert "Alpha" in result["recommendations"][0]["reason"]


def test_a_user_with_no_ratings_gets_no_collaborative_recommendation() -> None:
    model = ItemNeighborhood(neighbors=3).fit(_ratings())
    result = recommend_for_user(model, "new-user", _products(), _ratings().iloc[0:0])
    assert result["profile_status"] == "no_interactions"
    assert result["cold_start"] is True
    assert result["recommendations"] == []


def test_a_product_with_no_ratings_is_not_recommended() -> None:
    products = _products()
    products = pd.concat(
        [
            products,
            pd.DataFrame(
                [
                    {
                        "product_id": "new-product",
                        "product_name": "Unrated cream",
                        "brand": "Alpha",
                        "is_available": True,
                        "price": 12,
                    }
                ]
            ),
        ],
        ignore_index=True,
    )
    model = UserNeighborhood(neighbors=3).fit(_ratings())
    result = recommend_for_user(model, "u1", products, _ratings())
    assert "new-product" not in {item["product_id"] for item in result["recommendations"]}
    assert "new-product" not in model.item_index


def test_matrix_factorization_learns_the_observed_ratings() -> None:
    model = ExplicitFactorizer(factors=4, epochs=30, learning_rate=0.05, regularization=0.01).fit(
        _ratings()
    )
    metrics = evaluate_rating_predictions(model, _ratings())
    assert metrics["rmse"] is not None
    assert metrics["rmse"] < 0.5


def test_interaction_sample_keeps_missing_cells_missing() -> None:
    grid = interaction_sample(_ratings(), users=5, products=5)
    assert pd.isna(grid.loc["u1", "b1"])
    assert grid.loc["u1", "a1"] == 5


def test_a_saved_item_model_makes_the_same_recommendations(tmp_path: Path) -> None:
    model = ItemNeighborhood(neighbors=3).fit(_ratings())
    save_collaborative_model(model, tmp_path)
    loaded = load_collaborative_model(tmp_path)
    original = recommend_for_user(model, "u1", _products(), _ratings())
    restored = recommend_for_user(loaded, "u1", _products(), _ratings())
    assert [item["product_id"] for item in restored["recommendations"]] == [
        item["product_id"] for item in original["recommendations"]
    ]


def test_popularity_uses_item_means_for_the_rating() -> None:
    model = PopularityBaseline().fit(_ratings())
    predicted = model.predict_one("u1", "a3")
    assert predicted == model.item_means[model.item_index["a3"]]
