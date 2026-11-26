"""Dataset inspection for module 6.6.

The ranker is `personalization.service`. Importing this package does not
load or train it.
"""

from personalization.inspect import inspect_personalization_data, schema_inventory
from personalization.prepare import (
    analyze_interactions,
    interactions_from_amazon_reviews,
    products_from_amazon_metadata,
)

__all__ = [
    "analyze_interactions",
    "inspect_personalization_data",
    "interactions_from_amazon_reviews",
    "products_from_amazon_metadata",
    "schema_inventory",
]
