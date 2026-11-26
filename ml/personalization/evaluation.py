"""Leave-one-out ranking metrics.

Each user has one held-out product. Precision@K divides a hit by K.
Recall@K is 1 when that product is in the top K. NDCG@K uses binary
relevance, so a hit at rank r (1-based) scores 1 / log2(r + 1).
MAP@K averages 1 / r for a hit inside K. Catalog coverage is the share of
eligible products that appear in at least one top-K list.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence


def metrics_for_rank(rank: int | None, k: int) -> dict[str, float]:
    """Metrics for one relevant item. ``rank`` is 1-based and None when it is outside K."""

    if k < 1:
        raise ValueError("K must be at least 1.")
    if rank is None or rank > k or rank < 1:
        return {"precision": 0.0, "recall": 0.0, "ndcg": 0.0, "average_precision": 0.0}
    return {
        "precision": 1.0 / k,
        "recall": 1.0,
        "ndcg": 1.0 / math.log2(rank + 1),
        "average_precision": 1.0 / rank,
    }


def summarize(
    ranks: Iterable[int | None],
    recommended: Sequence[Sequence[str]],
    catalog_size: int,
    k: int,
) -> dict[str, float | int | None]:
    rows = list(ranks)
    if not rows or catalog_size <= 0:
        return {
            "k": k,
            "users": len(rows),
            "precision": None,
            "recall": None,
            "ndcg": None,
            "map": None,
            "catalog_coverage": None,
            "catalog_size": catalog_size,
            "products_recommended": 0,
        }
    totals = {"precision": 0.0, "recall": 0.0, "ndcg": 0.0, "average_precision": 0.0}
    for rank in rows:
        scores = metrics_for_rank(rank, k)
        for key in totals:
            totals[key] += scores[key]
    covered: set[str] = set()
    for ids in recommended:
        covered.update(str(product_id) for product_id in ids[:k])
    count = len(rows)
    return {
        "k": k,
        "users": count,
        "precision": round(totals["precision"] / count, 6),
        "recall": round(totals["recall"] / count, 6),
        "ndcg": round(totals["ndcg"] / count, 6),
        "map": round(totals["average_precision"] / count, 6),
        "catalog_coverage": round(len(covered) / catalog_size, 6),
        "catalog_size": catalog_size,
        "products_recommended": len(covered),
    }
