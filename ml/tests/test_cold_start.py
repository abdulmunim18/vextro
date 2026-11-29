"""Cold-start paths and leave-one-out metric definitions."""

from __future__ import annotations

import math

import pandas as pd
import pytest

from personalization.collaborative import ItemNeighborhood
from personalization.content import ContentIndex
from personalization.cold_start import ColdStartService
from personalization.evaluation import metrics_for_rank, summarize
from personalization.prepare import PersonalizationDataError


def _products() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "product_id": "rose1",
                "product_name": "Rose lotion",
                "description": "rose floral lotion",
                "brand": "Rose",
                "category": "Skin",
                "price": 12,
                "is_available": True,
            },
            {
                "product_id": "rose2",
                "product_name": "Rose cream",
                "description": "rose floral cream",
                "brand": "Rose",
                "category": "Skin",
                "price": 14,
                "is_available": True,
            },
            {
                "product_id": "mint1",
                "product_name": "Mint soap",
                "description": "mint cooling soap",
                "brand": "Mint",
                "category": "Bath",
                "price": 8,
                "is_available": True,
            },
            {
                "product_id": "luxury1",
                "product_name": "Luxury oil",
                "description": "rare orchid oil",
                "brand": "Orchid",
                "category": "Skin",
                "price": 80,
                "is_available": True,
            },
            {
                "product_id": "noprice",
                "product_name": "Plain balm",
                "description": "plain balm",
                "brand": "Plain",
                "category": "Skin",
                "price": None,
                "is_available": True,
            },
            {
                "product_id": "mist",
                "product_name": "Rose mist",
                "description": "rose floral mist",
                "brand": "Rose",
                "category": "Skin",
                "specifications": "spray bottle",
                "price": 11,
                "is_available": True,
            },
            {
                "product_id": "hidden",
                "product_name": "Hidden oil",
                "description": "rose floral oil",
                "brand": "Rose",
                "category": "Skin",
                "price": 10,
                "is_available": False,
            },
        ]
    )


def _ratings() -> pd.DataFrame:
    rows = [
        ("active", "rose1", 5, 0),
        ("active", "rose2", 5, 1),
        ("active", "mint1", 4, 2),
        ("helper", "rose1", 5, 0),
        ("limited", "rose1", 5, 0),
        ("low", "rose1", 1, 0),
    ]
    return pd.DataFrame(
        [
            {
                "user_id": user,
                "product_id": product,
                "rating": rating,
                "timestamp": pd.Timestamp("2024-01-01", tz="UTC") + pd.Timedelta(days=int(day)),
            }
            for user, product, rating, day in rows
        ]
    )


def _service() -> ColdStartService:
    content = ContentIndex(_products())
    content.fit(build_neighbors=False)
    collaborative = ItemNeighborhood(neighbors=2).fit(_ratings())
    return ColdStartService(content, collaborative, _products(), alpha=1.0)


def test_an_active_user_uses_the_hybrid_score() -> None:
    result = _service().recommend("active", _ratings(), limit=5)
    assert result["strategy"] == "hybrid"
    assert result["model_version"] == "hybrid_v1"
    assert "rose1" not in result["product_ids"]
    assert "rose2" not in result["product_ids"]
    assert "mint1" not in result["product_ids"]
    assert result["product_ids"]
    assert "budget" not in str(result["reason"]).lower()


def test_one_positive_rating_is_limited_activity_not_popularity() -> None:
    result = _service().recommend("limited", _ratings(), limit=5)
    assert result["strategy"] == "hybrid"
    assert "rose1" not in result["product_ids"]
    assert result["product_ids"]


def test_a_new_user_with_no_context_gets_popular_products() -> None:
    result = _service().recommend("new-user", _ratings().iloc[0:0], limit=3)
    assert result["strategy"] == "popularity"
    assert result["product_ids"][0] == "rose1"
    assert "hidden" not in result["product_ids"]
    assert "most people rated" in result["reason"]


def test_an_empty_history_uses_the_same_popularity_fallback() -> None:
    result = _service().recommend("empty", None, limit=3)
    assert result["strategy"] == "popularity"
    assert result["product_ids"][0] == "rose1"


def test_low_stars_are_not_treated_as_a_useful_profile() -> None:
    result = _service().recommend("low", _ratings(), limit=3)
    assert result["strategy"] == "popularity"


def test_a_missing_user_is_rejected() -> None:
    service = _service()
    with pytest.raises(PersonalizationDataError):
        service.recommend("  ", _ratings())
    with pytest.raises(PersonalizationDataError):
        service.recommend(None, _ratings())


def test_a_missing_product_returns_an_empty_list() -> None:
    result = _service().similar_products("does-not-exist")
    assert result["strategy"] == "missing_product"
    assert result["product_ids"] == []
    assert result["scores"] == []
    assert result["reason"] == "This product is not in the catalog."


def test_a_new_product_is_compared_by_its_text() -> None:
    result = _service().similar_products("mist")
    assert result["strategy"] == "new_product"
    assert "mist" not in result["product_ids"]
    assert "rose1" in result["product_ids"] or "rose2" in result["product_ids"]
    assert "no ratings" in result["reason"]
    assert "description" in result["reason"]
    assert "category" in result["reason"]


def test_a_stated_budget_keeps_only_priced_products_inside_it() -> None:
    result = _service().recommend("shopper", None, budget_max=20, limit=5)
    assert result["strategy"] == "context"
    assert result["user_id"] == "shopper"
    assert result["product_ids"] == ["rose1", "rose2", "mint1"]
    assert "luxury1" not in result["product_ids"]
    assert "noprice" not in result["product_ids"]
    assert "up to 20" in result["reason"]


def test_selected_categories_limit_the_list() -> None:
    result = _service().recommend("shopper", None, categories=["Skin"], budget_max=20, limit=5)
    assert result["strategy"] == "context"
    assert result["product_ids"] == ["rose1", "rose2", "mist"]
    assert "Skin" in result["reason"]
    assert "budget" in result["reason"]


def test_an_integer_user_id_is_preserved() -> None:
    result = _service().recommend(25, None, limit=2)
    assert result["user_id"] == 25
    assert result["strategy"] == "popularity"
    assert len(result["product_ids"]) == len(result["scores"])


def test_a_category_with_no_product_does_not_use_popularity() -> None:
    result = _service().recommend("shopper", None, categories=["Missing"], limit=5)
    assert result["strategy"] == "context"
    assert result["product_ids"] == []
    assert "Missing" in result["reason"]


def test_a_stopword_search_uses_popularity() -> None:
    result = _service().recommend("shopper", None, search_terms=["the"], limit=3)
    assert result["strategy"] == "popularity"
    assert result["product_ids"][0] == "rose1"


def test_an_unknown_search_word_stays_empty() -> None:
    result = _service().recommend("shopper", None, search_terms=["zzzzqqqq"], limit=3)
    assert result["strategy"] == "context"
    assert result["product_ids"] == []


def test_one_shared_category_is_not_cited_as_a_similarity_field() -> None:
    products = pd.DataFrame(
        [
            {
                "product_id": "a",
                "product_name": "Rose lotion",
                "description": "rose floral lotion",
                "brand": "Rose",
                "category": "Beauty",
                "is_available": True,
            },
            {
                "product_id": "b",
                "product_name": "Rose mist",
                "description": "rose floral mist",
                "brand": "Rose",
                "category": "Beauty",
                "is_available": True,
            },
            {
                "product_id": "c",
                "product_name": "Mint soap",
                "description": "mint soap",
                "brand": "Mint",
                "category": "Beauty",
                "is_available": True,
            },
        ]
    )
    content = ContentIndex(products)
    content.fit(build_neighbors=False)
    ratings = pd.DataFrame(
        {
            "user_id": ["u"],
            "product_id": ["a"],
            "rating": [5],
            "timestamp": [pd.Timestamp("2024-01-01", tz="UTC")],
        }
    )
    result = ColdStartService(content, ItemNeighborhood(neighbors=2).fit(ratings), products).similar_products("b")
    assert content.category_in_documents is False
    assert "category" not in result["reason"]
    assert "name" in result["reason"]
    assert "description" in result["reason"]
    assert "brand" in result["reason"]


def test_rank_metrics_for_a_single_held_out_product() -> None:
    top = metrics_for_rank(1, 5)
    assert top["precision"] == 0.2
    assert top["recall"] == 1
    assert top["ndcg"] == 1
    assert top["average_precision"] == 1
    second = metrics_for_rank(2, 5)
    assert second["ndcg"] == pytest.approx(1 / math.log2(3))
    assert second["average_precision"] == 0.5
    missed = metrics_for_rank(None, 5)
    assert missed["recall"] == 0
    summary = summarize([1, None], [["rose1", "rose2"], ["mint1"]], catalog_size=4, k=5)
    assert summary["recall"] == 0.5
    assert summary["map"] == 0.5
    assert summary["products_recommended"] == 3
    assert summary["catalog_coverage"] == 0.75
