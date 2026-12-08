"""Module 6.6: recommendations follow what the shopper does."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from personalization import behaviour
from personalization.content import ContentIndex
from personalization.service import recommend_from_records

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


def _phone(product_id: int, name: str, price: float = 50_000) -> dict[str, object]:
    return {
        "product_id": product_id,
        "product_name": name,
        "category": "Smartphones",
        "brand": name.split()[0],
        "description": f"{name} android smartphone with amoled screen and camera",
        "price": price,
    }


def _laptop(product_id: int, name: str) -> dict[str, object]:
    return {
        "product_id": product_id,
        "product_name": name,
        "category": "Laptops",
        "brand": name.split()[0],
        "description": f"{name} windows laptop with ssd storage and keyboard",
        "price": 150_000,
    }


CATALOG = [
    _phone(1, "Samsung Galaxy A55"),
    _phone(2, "Samsung Galaxy A35"),
    _phone(3, "Infinix Note 40", price=40_000),
    _laptop(4, "HP Pavilion 15"),
    _laptop(5, "HP Victus 16"),
    _laptop(6, "Lenovo IdeaPad Slim"),
]


def _event(user: int, product: int, kind: str = "view", days_ago: float = 1) -> dict[str, object]:
    return {
        "user_id": user,
        "product_id": product,
        "interaction_type": kind,
        "timestamp": NOW - timedelta(days=days_ago),
    }


def _recommend(user: int, events: list[dict[str, object]], **options) -> dict[str, object]:
    return recommend_from_records(user, CATALOG, events, include_strategy=True, now=NOW, **options)


def test_two_shoppers_with_different_actions_get_different_lists() -> None:
    events = [_event(1, 1), _event(2, 4)]
    phone_fan = _recommend(1, events, limit=2)
    laptop_fan = _recommend(2, events, limit=2)

    assert phone_fan["strategy"] == laptop_fan["strategy"] == "behaviour"
    assert phone_fan["product_ids"][0] == 2  # the other Samsung phone
    assert laptop_fan["product_ids"][0] == 5  # the other HP laptop
    assert 1 not in phone_fan["product_ids"]
    assert phone_fan["reason"] == "Suggested because you viewed Samsung Galaxy A55."


def test_new_actions_change_the_list() -> None:
    before = _recommend(1, [_event(1, 1, days_ago=20)], limit=1)
    after = _recommend(1, [_event(1, 1, days_ago=20), _event(1, 4, "wishlist", days_ago=0)], limit=1)

    assert before["product_ids"] == [2]
    assert after["product_ids"] == [5]
    assert after["reason"] == "Suggested because you saved HP Pavilion 15."


def test_a_search_alone_personalises() -> None:
    result = recommend_from_records(
        1,
        CATALOG,
        [],
        search_history=[{"query": "lenovo laptop", "timestamp": NOW}],
        include_strategy=True,
        now=NOW,
    )
    assert result["strategy"] == "behaviour"
    assert result["product_ids"][0] == 6
    assert result["reason"] == 'Suggested because you searched for "lenovo laptop".'


def test_budget_filters_apply_to_personal_results() -> None:
    result = _recommend(1, [_event(1, 1)], budget_max=45_000)
    assert result["product_ids"] == [3]
    assert result["strategy"] == "behaviour"


def test_a_shopper_without_actions_is_told_the_list_is_popularity() -> None:
    events = [_event(2, 4), _event(3, 4), _event(3, 5)]
    result = _recommend(9, events)

    assert result["strategy"] == "popular"
    assert result["product_ids"][:2] == [4, 5]
    assert "not personalised" in result["reason"]


def test_actions_older_than_the_lookback_do_not_count() -> None:
    result = _recommend(1, [_event(1, 1, days_ago=behaviour.LOOKBACK_DAYS + 1)])
    assert result["strategy"] == "catalog"
    assert "not personalised" in result["reason"]


def test_the_account_without_any_action_keeps_the_cold_start_answer() -> None:
    result = recommend_from_records(1, CATALOG, [], include_strategy=True)
    assert result["strategy"] == "catalog"
    assert result["model_version"] == "hybrid_v1"


def test_co_viewing_links_products_with_different_text() -> None:
    strengths = behaviour.decayed_strengths(
        [_event(user, product) for user in (1, 2, 3) for product in (1, 4)] + [_event(9, 1)],
        now=NOW,
        half_life_days=30,
    )
    index = ContentIndex(pd.DataFrame(CATALOG).assign(product_id=lambda frame: frame["product_id"].astype(str)))
    index.fit(build_neighbors=False)
    ranker = behaviour.BehaviourRanker(index, strengths, alpha=0.0)

    items = ranker.user_items("9")
    ranked = ranker.rank(ranker.scores(items, []), allowed=set(ranker.ids), exclude=ranker.seen("9"), limit=3)
    assert ranked[0][0] == "4"


def test_older_actions_weigh_less_and_low_ratings_add_nothing() -> None:
    strengths = behaviour.decayed_strengths(
        [
            _event(1, 1, days_ago=30),
            _event(1, 2, days_ago=0),
            {"user_id": 1, "product_id": 3, "rating": 1, "timestamp": NOW},
        ],
        now=NOW,
        half_life_days=30,
    ).set_index("product_id")["strength"]

    assert strengths["1"] == pytest.approx(0.5)
    assert strengths["2"] == pytest.approx(1.0)
    assert strengths["3"] == 0.0


def _ranker(events: list[dict[str, object]], alpha: float) -> behaviour.BehaviourRanker:
    index = ContentIndex(pd.DataFrame(CATALOG).assign(product_id=lambda frame: frame["product_id"].astype(str)))
    index.fit(build_neighbors=False)
    strengths = behaviour.decayed_strengths(events, now=NOW, half_life_days=30)
    return behaviour.BehaviourRanker(index, strengths, alpha=alpha)


def test_a_place_is_kept_for_a_product_nobody_has_acted_on_yet() -> None:
    # Shopper 9 viewed phone 1. Others pair it with laptops 4 and 5; nobody has
    # seen phones 2 and 3, so only their text can bring them in.
    events = [_event(user, product) for user in (1, 2, 3) for product in (1, 4, 5)] + [_event(9, 1)]
    ranker = _ranker(events, alpha=0.1)
    options = {"allowed": set(ranker.ids), "exclude": ranker.seen("9"), "limit": 2}
    scores = ranker.scores(ranker.user_items("9"), [])

    without = [product_id for product_id, _score in ranker.rank(scores, **options)]
    with_place = ranker.rank(scores, new_places=1, **options)

    assert without == ["4", "5"]
    assert [product_id for product_id, _score in with_place] == ["4", "2"]
    assert with_place[0][1] >= with_place[1][1]


def test_kept_places_scale_with_the_list_and_are_filled_when_nothing_is_new() -> None:
    assert [behaviour.new_product_places(limit, 0.2) for limit in (1, 5, 10, 20)] == [0, 1, 2, 4]
    assert behaviour.new_product_places(10, 0.0) == 0

    events = [_event(1, product) for product in (1, 2, 3, 4, 5, 6)] + [_event(9, 1)]
    ranker = _ranker(events, alpha=0.5)
    ranked = ranker.rank(
        ranker.scores(ranker.user_items("9"), []),
        allowed=set(ranker.ids),
        exclude=ranker.seen("9"),
        limit=3,
        new_places=2,
    )
    assert len(ranked) == 3
