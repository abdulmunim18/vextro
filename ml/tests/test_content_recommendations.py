"""Content-based recommendations on a labeled fixture and the public catalog loader."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from personalization.catalog import products_from_cell_phone_items
from personalization.content import ContentIndex, top_k_cosine
from personalization.prepare import PersonalizationDataError


def _products() -> pd.DataFrame:
    return pd.DataFrame(
        [
            _product("a1", "Alpha camera phone", "Alpha", "bright camera", "camera 12"),
            _product("a2", "Alpha camera handset", "Alpha", "bright camera", "camera 12"),
            _product("a3", "Alpha camera device", "Alpha", "bright camera", "camera 12"),
            _product("b1", "Beta battery phone", "Beta", "long battery", "battery 4000"),
            _product("b2", "Beta battery handset", "Beta", "long battery", "battery 4000"),
            _product("empty", "the and of", None, None, None),
            _product("gamma", "Gamma radio", None, None, None),
            _product("gamma2", "Gamma radio set", None, None, None),
            _product("hidden", "Alpha camera spare", "Alpha", "bright camera", "camera 12", is_available=False),
            _product("free", "Alpha camera gift", "Alpha", "bright camera", "camera 12", price=0),
            _product("nameless", None, "Alpha", "bright camera", "camera 12"),
        ]
    )


def _product(
    product_id: str,
    name: str | None,
    brand: str | None,
    description: str | None,
    specifications: str | None,
    *,
    is_available: bool = True,
    price: float | None = None,
) -> dict[str, object]:
    return {
        "product_id": product_id,
        "product_name": name,
        "brand": brand,
        "category": "Widgets",
        "description": description,
        "specifications": specifications,
        "price": price,
        "is_available": is_available,
    }


def _history(*rows: tuple[str, str, int | None]) -> pd.DataFrame:
    records = [
        {
            "user_id": "user",
            "product_id": product_id,
            "interaction_type": interaction_type,
            "rating": rating,
        }
        for product_id, interaction_type, rating in rows
    ]
    return pd.DataFrame(
        records,
        columns=["user_id", "product_id", "interaction_type", "rating"],
    )


def _fit() -> ContentIndex:
    return ContentIndex(_products(), neighbor_count=5).fit()


def test_a_user_with_several_purchases_gets_the_same_brand_and_not_the_purchased_items() -> None:
    index = _fit()
    result = index.recommend(
        "user",
        _history(("a1", "verified_purchase", None), ("a2", "verified_purchase", None), ("b1", "view", None)),
    )
    identifiers = [item["product_id"] for item in result["recommendations"]]
    assert result["profile_status"] == "ready"
    assert "a1" not in identifiers
    assert "a2" not in identifiers
    assert "b1" in identifiers
    assert identifiers[0] == "a3"
    assert "purchased several Alpha products" in result["recommendations"][0]["reason"]
    beta = [item for item in result["recommendations"] if item["brand"] == "Beta"]
    assert beta
    assert "viewed" in beta[0]["reason"]
    assert "purchased" not in beta[0]["reason"]
    assert "hidden" not in identifiers
    assert "free" not in identifiers
    assert "nameless" not in identifiers


def test_one_purchase_returns_a_neighbor_and_hides_the_purchased_product() -> None:
    index = _fit()
    result = index.recommend("user", _history(("b1", "verified_purchase", None)))
    identifiers = [item["product_id"] for item in result["recommendations"]]
    assert "b1" not in identifiers
    assert identifiers[0] == "b2"
    assert "Beta battery phone" in result["recommendations"][0]["reason"]
    assert "purchased" in result["recommendations"][0]["reason"]
    assert "viewed" not in result["recommendations"][0]["reason"]


def test_a_view_can_return_the_viewed_product() -> None:
    index = _fit()
    result = index.recommend("user", _history(("a1", "view", None)))
    assert result["recommendations"][0]["product_id"] == "a1"
    assert result["recommendations"][0]["reason"] == "Recommended because you viewed this product."


def test_no_interactions_returns_an_empty_list() -> None:
    index = _fit()
    result = index.recommend("user", _history())
    assert result["profile_status"] == "no_interactions"
    assert result["recommendations"] == []


def test_missing_metadata_still_matches_the_product_name() -> None:
    index = _fit()
    result = index.recommend("user", _history(("gamma", "verified_purchase", None)))
    identifiers = [item["product_id"] for item in result["recommendations"]]
    assert "gamma2" in identifiers
    assert "gamma" not in identifiers


def test_a_product_with_no_usable_text_has_no_neighbors() -> None:
    index = _fit()
    assert index.similar_products("empty") == []
    result = index.recommend("user", _history(("empty", "verified_purchase", None)))
    assert result["profile_status"] == "no_similar_products"
    assert result["recommendations"] == []


def test_a_low_rating_does_not_count_as_a_like() -> None:
    index = _fit()
    result = index.recommend("user", _history(("a1", "review", 1)))
    assert result["profile_status"] == "no_positive_interactions"
    assert result["recommendations"] == []


def test_an_unknown_product_does_not_invent_a_profile() -> None:
    index = _fit()
    result = index.recommend("user", _history(("missing", "verified_purchase", None)))
    assert result["profile_status"] == "no_known_products"


def test_weights_can_be_changed() -> None:
    products = _products()
    default = ContentIndex(products).fit()
    viewed = ContentIndex(products, weights={"view": 10, "verified_purchase": 1}).fit()
    history = _history(("a1", "view", None), ("b1", "verified_purchase", None))
    assert default.recommend("user", history)["recommendations"][0]["product_id"] == "b2"
    assert viewed.recommend("user", history)["recommendations"][0]["product_id"] == "a1"
    with pytest.raises(PersonalizationDataError):
        ContentIndex(products, weights={"view": -1}).fit()


def test_a_constant_category_is_not_a_vocabulary_term() -> None:
    index = _fit()
    assert index.vectorizer is not None
    assert "widgets" not in index.vectorizer.vocabulary_


def test_chunked_neighbors_match_the_full_similarity_block() -> None:
    index = _fit()
    full_index, full_score = top_k_cosine(index._matrix, 3, chunk_size=2, full_matrix_limit=100)
    chunk_index, chunk_score = top_k_cosine(index._matrix, 3, chunk_size=2, full_matrix_limit=0)
    assert full_index.tolist() == chunk_index.tolist()
    assert np.allclose(full_score, chunk_score)


def test_repeat_purchase_can_be_allowed() -> None:
    products = _products()
    index = ContentIndex(products, allow_repeat_purchase=True).fit()
    result = index.recommend("user", _history(("b1", "verified_purchase", None)))
    assert result["recommendations"][0]["product_id"] == "b1"


def test_cell_phone_prices_use_the_lower_listed_amount() -> None:
    products = products_from_cell_phone_items(
        pd.DataFrame(
            [
                {"asin": "A", "brand": "Nokia", "title": "Nokia phone", "prices": "$20.00,$40.00"},
                {"asin": "B", "brand": "Nokia", "title": "Other phone", "prices": None},
                {"asin": "C", "brand": "Nokia", "title": "   ", "prices": "$10.00"},
            ]
        )
    )
    assert list(products["product_id"]) == ["A", "B"]
    assert products.loc[products["product_id"].eq("A"), "price"].iloc[0] == 20
    assert products.loc[products["product_id"].eq("A"), "currency"].iloc[0] == "USD"
    assert pd.isna(products.loc[products["product_id"].eq("B"), "price"].iloc[0])
    assert products["description"].isna().all()
    assert products["specifications"].isna().all()
    assert set(products["category"]) == {"Cell Phones"}
    assert set(products["source"]) == {"amazon_cell_phones_public_catalog"}
