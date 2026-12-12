"""Tests for the personalization schema inventory and public-data mapping."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from personalization.inspect import live_database_status, schema_inventory
from personalization.prepare import (
    PersonalizationDataError,
    analyze_interactions,
    interaction_coordinates,
    interactions_from_amazon_reviews,
    prepare_public_files,
    products_from_amazon_metadata,
)


def test_vextro_models_have_catalog_tables_and_one_event_table() -> None:
    inventory = schema_inventory()
    tables = set(inventory["model_tables"])
    assert {"users", "canonical_products", "categories", "brands", "product_listings"} <= tables
    assert "user_events" in tables
    assert "watchlists" not in tables
    assert "search_history" not in tables
    assert inventory["event_tables_found"] == ["user_events"]
    assert "purchases" in inventory["absent_event_tables"]
    assert inventory["consumer_events_available"] is True
    assert inventory["catalog"]["prices"]["defined"] is True
    assert inventory["related_tables"]["price_alerts"]["defined"] is True
    assert inventory["related_tables"]["sales_records"]["defined"] is True


def test_a_missing_password_is_not_reported_as_zero_interactions() -> None:
    status = live_database_status({})
    assert status["connected"] is False
    assert status["row_counts"] is None


def test_amazon_metadata_keeps_a_real_price_and_leaves_a_missing_price_empty() -> None:
    products = products_from_amazon_metadata(
        [
            {
                "parent_asin": "A1",
                "title": "Example Phone",
                "main_category": "Cell Phones & Accessories",
                "store": "Example Brand",
                "description": ["A clear screen."],
                "features": ["128 GB"],
                "details": {"RAM": "8 GB"},
                "price": "None",
            },
            {
                "parent_asin": "A1",
                "title": "Example Phone",
                "store": "Example Brand",
                "price": "$499.50",
            },
            {
                "parent_asin": "A2",
                "title": "Plain Case",
                "categories": ["Accessories", "Cases"],
                "price": None,
            },
        ]
    )
    priced = products.loc[products["product_id"] == "A1"].iloc[0]
    assert priced["price"] == 499.5
    assert priced["currency"] == "USD"
    assert priced["brand"] == "Example Brand"
    assert "128 GB" in priced["specifications"]
    assert priced["source"] == "amazon_reviews_2023_cell_phones"
    plain = products.loc[products["product_id"] == "A2"].iloc[0]
    assert plain["category"] == "Accessories"
    assert pd.isna(plain["price"])
    # pandas 3 stores the missing currency of a text column as NaN.
    assert pd.isna(plain["currency"])


def test_reviews_are_not_turned_into_views_or_user_names() -> None:
    interactions = interactions_from_amazon_reviews(
        [
            {
                "user_id": "U1",
                "parent_asin": "A1",
                "timestamp": 1_588_687_728_923,
                "verified_purchase": False,
            },
            {
                "user_id": "U1",
                "parent_asin": "A1",
                "timestamp": 1_588_687_728_923,
                "verified_purchase": False,
            },
            {
                "user_id": "U1",
                "parent_asin": "A2",
                "timestamp": 1_600_000_000,
                "verified_purchase": True,
            },
            {
                "user_id": "U2",
                "asin": "A1",
                "timestamp": 1_600_000_100,
                "verified_purchase": False,
            },
            {
                "user_id": "U3",
                "parent_asin": "A2",
                "timestamp": 1_600_000_200,
                "verified_purchase": False,
            },
            {"name": "Amazon Customer", "parent_asin": "A1", "timestamp": 1_600_000_300},
            {"user_id": "U4", "parent_asin": "A1"},
        ]
    )
    assert set(interactions["interaction_type"]) == {"review", "verified_purchase"}
    assert "view" not in set(interactions["interaction_type"])
    assert "Amazon Customer" not in set(interactions["user_id"])
    assert len(interactions) == 4
    purchased = interactions.loc[interactions["interaction_type"] == "verified_purchase"]
    assert list(purchased["product_id"]) == ["A2"]
    assert interactions["source"].eq("amazon_reviews_2023_cell_phones").all()


def test_interaction_summary_uses_only_observed_event_types() -> None:
    interactions = interactions_from_amazon_reviews(
        [
            {"user_id": "U1", "parent_asin": "A1", "timestamp": 1_600_000_001, "verified_purchase": False},
            {"user_id": "U1", "parent_asin": "A1", "timestamp": 1_600_000_002, "verified_purchase": False},
            {"user_id": "U1", "parent_asin": "A2", "timestamp": 1_600_000_003, "verified_purchase": True},
            {"user_id": "U2", "parent_asin": "A1", "timestamp": 1_600_000_004, "verified_purchase": False},
            {"user_id": "U3", "parent_asin": "A2", "timestamp": 1_600_000_005, "verified_purchase": False},
        ]
    )
    products = products_from_amazon_metadata(
        [
            {"parent_asin": "A1", "title": "Phone"},
            {"parent_asin": "A2", "title": "Case"},
            {"parent_asin": "A3", "title": "Charger"},
        ]
    )
    summary = analyze_interactions(interactions, products)
    matrix = interaction_coordinates(interactions)
    assert summary["users"] == 3
    assert summary["products_in_interactions"] == 2
    assert summary["catalog_products"] == 3
    assert summary["catalog_products_without_interactions"] == 1
    assert summary["interactions"] == 5
    assert summary["unique_user_product_pairs"] == 4
    assert summary["interaction_distribution"] == {"review": 4, "verified_purchase": 1}
    assert summary["interactions_per_user"]["minimum"] == 1
    assert summary["interactions_per_user"]["median"] == 1
    assert summary["interactions_per_user"]["maximum"] == 3
    assert summary["interactions_per_user"]["users_with_one_interaction"] == 2
    assert summary["density"] == pytest.approx(4 / 6)
    assert summary["sparsity"] == pytest.approx(1 - 4 / 6)
    assert summary["most_viewed"] == []
    assert summary["view_events_present"] is False
    assert summary["most_purchased"] == [{"product_id": "A2", "count": 1}]
    assert matrix["values"] == [2, 1, 1, 1]
    assert matrix["density"] == pytest.approx(4 / 6)


def test_missing_public_files_do_not_create_activity(tmp_path: Path) -> None:
    with pytest.raises(PersonalizationDataError, match="No synthetic user activity"):
        prepare_public_files(tmp_path / "reviews.jsonl", tmp_path / "meta.jsonl")


def test_an_empty_interaction_table_has_no_density() -> None:
    empty = interactions_from_amazon_reviews([])
    summary = analyze_interactions(empty)
    matrix = interaction_coordinates(empty)
    assert summary["interactions"] == 0
    assert summary["sparsity"] is None
    assert summary["most_viewed"] == []
    assert summary["most_purchased"] == []
    assert matrix["density"] is None
