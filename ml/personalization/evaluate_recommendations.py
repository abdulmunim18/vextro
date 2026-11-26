"""Held-out Precision, Recall, NDCG, MAP, and catalog coverage.

History for a test rating is that user's earlier ratings only. The test
rating is not used to build the profile, the neighbor model, or the
popularity counts. Product text for a held-out item may be used, because
that text is an item feature rather than a future interaction.

The tuned hybrid weight remains alpha 1. This script does not retune it
and does not overwrite the saved collaborative model.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from huggingface_hub import hf_hub_download

from personalization.cold_start import ColdStartService
from personalization.collaborative import (
    NEIGHBORS,
    ItemNeighborhood,
    _eligible_ids,
    _matrices,
    load_collaborative_model,
)
from personalization.content import ContentIndex
from personalization.evaluation import summarize
from personalization.hybrid import (
    HybridRecommender,
    _id_rank,
    combine_scores,
    normalize_scores,
)
from personalization.ratings_data import (
    catalog_from_metadata,
    chronological_splits,
    explode_reviewer_rows,
    read_table,
)

SOURCE = "amazon_luxury_beauty_2018_5core"
DATASET = "smartcat/Amazon_Luxury_Beauty_2018"
ARTIFACTS = Path(__file__).resolve().parents[1] / "artifacts" / "personalization"
FIGURES = Path(__file__).resolve().parents[1] / "figures"
LIMITS = (5, 10)
TOP = 10


def run() -> dict[str, object]:
    review_path = Path(
        hf_hub_download(DATASET, "reviews/train-00000-of-00001.parquet", repo_type="dataset")
    )
    metadata_path = Path(
        hf_hub_download(DATASET, "metadata/train-00000-of-00001.parquet", repo_type="dataset")
    )
    ratings = explode_reviewer_rows(read_table(review_path), SOURCE)
    catalog = catalog_from_metadata(read_table(metadata_path), SOURCE)
    train, validation, test = chronological_splits(ratings)
    history = pd.concat([train, validation], ignore_index=True)
    print("split", len(train), len(validation), len(test), flush=True)
    print("fitting content", flush=True)
    content = ContentIndex(catalog)
    content.fit(build_neighbors=False)
    if content.vectorizer is None:
        raise RuntimeError("The content index did not fit a vectorizer.")
    print("content terms", len(content.vectorizer.vocabulary_), flush=True)
    collaborative, model_note = _collaborative_model(history)
    print(model_note, flush=True)
    print("scoring held-out users", flush=True)
    measured = _score(content, collaborative, catalog, history, test)
    payload = _payload(catalog, content, collaborative, train, validation, test, measured, model_note)
    examples = _examples(content, collaborative, catalog, history, test, measured)
    payload["examples"] = examples["notes"]
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    FIGURES.mkdir(parents=True, exist_ok=True)
    (ARTIFACTS / "recommendation_evaluation.json").write_text(
        json.dumps(payload, indent=2),
        encoding="utf-8",
    )
    (ARTIFACTS / "recommendation_response.json").write_text(
        json.dumps(examples["response"], indent=2),
        encoding="utf-8",
    )
    _plot(payload)
    print("wrote recommendation_evaluation.json", flush=True)
    return payload


def _collaborative_model(history: pd.DataFrame) -> tuple[ItemNeighborhood, str]:
    expected = _matrices(history)[0]
    saved = ARTIFACTS / "collaborative_model.npz"
    if saved.exists():
        loaded = load_collaborative_model(ARTIFACTS)
        raw = loaded._raw
        if (
            isinstance(loaded, ItemNeighborhood)
            and raw is not None
            and raw.shape == expected.shape
            and int(raw.nnz) == int(expected.nnz)
            and round(float(raw.sum()), 5) == round(float(expected.sum()), 5)
        ):
            return loaded, (
                f"Reused the saved item-based model ({int(raw.nnz)} stored ratings). "
                "The file was not overwritten."
            )
    print("saved model does not match train+validation; refitting in memory", flush=True)
    model = ItemNeighborhood(neighbors=NEIGHBORS).fit(history)
    return model, (
        "The saved collaborative model did not match train plus validation, "
        "so an item-based model was fit in memory. collaborative_model.npz was not overwritten."
    )


def _score(
    content: ContentIndex,
    collaborative: ItemNeighborhood,
    catalog: pd.DataFrame,
    history: pd.DataFrame,
    test: pd.DataFrame,
) -> dict[str, object]:
    recommender = HybridRecommender(content, collaborative, alpha=1.0, normalization="rating_scale")
    eligible_ids = _eligible_ids(catalog)
    content_ids = set(content.indexed_product_ids())
    histories = {str(user): frame for user, frame in history.groupby("user_id", sort=False)}
    empty = history.iloc[0:0]
    order = _popularity_order(collaborative, eligible_ids)
    labels = test.loc[test["product_id"].astype(str).isin(eligible_ids)]
    ranks = {
        "collaborative": [],
        "content": [],
        "popularity": [],
        "policy": [],
    }
    lists: dict[str, list[list[str]]] = {name: [] for name in ranks}
    cold_positions: list[int] = []
    cold_in_content = 0
    content_ready_users = 0
    unscored = {"collaborative": 0, "content": 0}
    universe: list[str] | None = None
    id_rank = np.zeros(0, dtype=int)
    location: dict[str, int] = {}
    for index, record in enumerate(labels.itertuples(index=False), start=1):
        user_id = str(record.user_id)
        target = str(record.product_id)
        channels = recommender.candidate_channels(user_id, catalog, histories.get(user_id, empty))
        if universe is None:
            universe = [str(product_id) for product_id in channels["product_ids"]]
            id_rank = _id_rank(universe)
            location = {product_id: position for position, product_id in enumerate(universe)}
        content_values = np.asarray(channels["content"], dtype=float)
        collaborative_values = np.asarray(channels["collaborative"], dtype=float)
        evidence = np.asarray(channels["evidence"], dtype=float)
        counts = np.asarray(channels["counts"], dtype=float)
        target_index = location.get(target)
        content_norm, collaborative_norm = normalize_scores(
            content_values,
            collaborative_values,
            "rating_scale",
        )
        ready = bool(np.isfinite(content_values).any())
        if ready:
            content_ready_users += 1
        seen = set(histories.get(user_id, empty)["product_id"].astype(str))
        popular_ids, popular_rank = _take(order, seen, target, TOP)
        for alpha, name in ((0.0, "collaborative"), (1.0, "content")):
            hybrid = combine_scores(content_norm, collaborative_norm, alpha)
            identifiers, rank = _top_and_rank(hybrid, evidence, counts, id_rank, universe, target_index, TOP)
            ranks[name].append(rank)
            lists[name].append(identifiers)
            if rank is None:
                unscored[name] += 1
        ranks["popularity"].append(popular_rank)
        lists["popularity"].append(popular_ids)
        if ready:
            ranks["policy"].append(ranks["content"][-1])
            lists["policy"].append(lists["content"][-1])
        else:
            ranks["policy"].append(popular_rank)
            lists["policy"].append(popular_ids)
        if target not in collaborative.item_index:
            cold_positions.append(len(ranks["content"]) - 1)
            if target in content_ids:
                cold_in_content += 1
        if index % 1000 == 0:
            print("scored", index, flush=True)
    return {
        "eligible_rows": len(ranks["content"]),
        "catalog_size": len(eligible_ids),
        "content_ready_users": content_ready_users,
        "unscored": unscored,
        "ranks": ranks,
        "lists": lists,
        "cold_positions": cold_positions,
        "cold_in_content": cold_in_content,
        "popularity_order": order,
    }


def _top_and_rank(
    hybrid: np.ndarray,
    evidence: np.ndarray,
    counts: np.ndarray,
    id_rank: np.ndarray,
    universe: list[str],
    target_index: int | None,
    limit: int,
) -> tuple[list[str], int | None]:
    ranking = np.where(np.isfinite(hybrid), hybrid, -np.inf)
    order = np.lexsort((id_rank, -counts, -evidence, -ranking))
    finite_order = order[np.isfinite(hybrid[order])]
    top = [universe[int(position)] for position in finite_order[:limit]]
    if target_index is None:
        return top, None
    matches = np.flatnonzero(finite_order == target_index)
    if matches.size == 0:
        return top, None
    return top, int(matches[0]) + 1


def _popularity_order(model: ItemNeighborhood, eligible: set[str]) -> list[str]:
    """Highest training rating count, then higher average, then product id."""

    ranked: list[tuple[int, float, str]] = []
    for product_id in eligible:
        position = model.item_index.get(product_id)
        if position is None:
            continue
        count = int(model.item_counts[position])
        if count <= 0:
            continue
        ranked.append((count, float(model.item_means[position]), product_id))
    ranked.sort(key=lambda item: (-item[0], -item[1], item[2]))
    return [product_id for _count, _mean, product_id in ranked]


def _take(order: list[str], seen: set[str], target: str, limit: int) -> tuple[list[str], int | None]:
    chosen: list[str] = []
    rank = None
    for product_id in order:
        if product_id in seen:
            continue
        chosen.append(product_id)
        if product_id == target:
            rank = len(chosen)
        if len(chosen) >= limit:
            break
    if rank is not None and rank > limit:
        rank = None
    return chosen, rank


def _metrics(measured: dict[str, object], name: str, positions: list[int] | None = None) -> dict[str, object]:
    ranks = measured["ranks"][name]
    lists = measured["lists"][name]
    if positions is not None:
        ranks = [ranks[index] for index in positions]
        lists = [lists[index] for index in positions]
    return {
        f"k_{k}": {
            **summarize(ranks, lists, int(measured["catalog_size"]), k),
            "hits": sum(1 for rank in ranks if rank is not None and rank <= k),
        }
        for k in LIMITS
    }


def _payload(
    catalog: pd.DataFrame,
    content: ContentIndex,
    collaborative: ItemNeighborhood,
    train: pd.DataFrame,
    validation: pd.DataFrame,
    test: pd.DataFrame,
    measured: dict[str, object],
    model_note: str,
) -> dict[str, object]:
    names = catalog.set_index("product_id")["product_name"]
    popular = []
    for product_id in measured["popularity_order"][:20]:
        position = collaborative.item_index[product_id]
        popular.append(
            {
                "product_id": product_id,
                "product_name": None if product_id not in names.index else str(names.loc[product_id]),
                "rating_count": int(collaborative.item_counts[position]),
                "average_rating": round(float(collaborative.item_means[position]), 6),
            }
        )
    cold_positions = measured["cold_positions"]
    content_metrics = _metrics(measured, "content")
    return {
        "source": SOURCE,
        "dataset": DATASET,
        "model_version": "hybrid_v1",
        "what_this_measures": (
            "Leave-one-out ranking of the latest rating. Precision@K is 1/K on a hit. "
            "Recall@K is 1 when the held-out product is in the top K. "
            "NDCG@K is 1/log2(rank+1) for a hit at that 1-based rank. "
            "MAP@K is 1/rank for a hit inside K. "
            "Catalog coverage is the share of eligible catalog products that appear in any top-K list."
        ),
        "leakage": (
            "The test rating is excluded from the user profile, the item neighborhood, and the popularity counts. "
            "The held-out product's title and description may be used. That text is an item feature."
        ),
        "not_measured_on_this_file": (
            "Selected category, budget, brand preference, and search interest were not collected in this file. "
            "Those paths are covered by unit tests on a fixture catalog. "
            "No age, gender, or location is used. The VEXTRO user table does not store them."
        ),
        "split": {
            "rule": "Latest rating is test when the user has at least two ratings. The rating before that is validation when the user has at least three. Evaluation history is train plus validation.",
            "train_ratings": int(len(train)),
            "validation_ratings": int(len(validation)),
            "test_ratings": int(len(test)),
            "eligible_test_rows": int(measured["eligible_rows"]),
            "catalog_products": int(measured["catalog_size"]),
        },
        "models": {
            "content": "TF-IDF cosine on title, brand, and description, refit for this run and not saved as a new joblib.",
            "content_terms": int(len(content.vectorizer.vocabulary_)) if content.vectorizer is not None else None,
            "collaborative": model_note,
            "hybrid_alpha": 1.0,
            "normalization": "rating_scale",
            "stored_ratings": None if collaborative._raw is None else int(collaborative._raw.nnz),
        },
        "popularity_ranking": (
            "Eligible products with at least one training rating, highest rating count first, "
            "then higher average rating, then product id ascending. "
            "If fewer than K products have been rated, the list is not padded with never-rated products. "
            "A product the user has already rated is skipped. "
            "Counts come from the model fit without the test rating."
        ),
        "policy": (
            "The service uses the hybrid score when the user has a 3, 4, or 5 star rating of an indexed product. "
            "At alpha 1 a 1 or 2 star history is not a useful profile, so the service uses popularity when no category, brand, budget, or search text was supplied. "
            "This file has no such preferences, so those users are counted under popularity."
        ),
        "content_ready_users": int(measured["content_ready_users"]),
        "rows_without_a_finite_score": measured["unscored"],
        "metrics": {
            "collaborative_alpha_0": _metrics(measured, "collaborative"),
            "content_alpha_1": content_metrics,
            "hybrid_alpha_1": content_metrics,
            "popularity": _metrics(measured, "popularity"),
            "cold_start_policy": _metrics(measured, "policy"),
        },
        "held_out_products_absent_from_the_collaborative_index": {
            "rows": len(cold_positions),
            "rows_whose_product_is_in_the_content_index": int(measured["cold_in_content"]),
            "content_alpha_1": _metrics(measured, "content", cold_positions),
            "popularity": _metrics(measured, "popularity", cold_positions),
            "note": (
                "These products have no training rating, so popularity and the item neighborhood cannot rank them from interactions. "
                "The content arm can still rank them from title and description."
            ),
        },
        "popular_products": popular,
    }


def _examples(
    content: ContentIndex,
    collaborative: ItemNeighborhood,
    catalog: pd.DataFrame,
    history: pd.DataFrame,
    test: pd.DataFrame,
    measured: dict[str, object],
) -> dict[str, object]:
    service = ColdStartService(
        content,
        collaborative,
        catalog,
        alpha=1.0,
        normalization="rating_scale",
    )
    eligible = _eligible_ids(catalog)
    sizes = history.groupby(history["user_id"].astype(str)).size()
    labeled = test.loc[test["product_id"].astype(str).isin(eligible)].copy()
    labeled["user_id"] = labeled["user_id"].astype(str)
    labeled["product_id"] = labeled["product_id"].astype(str)
    labeled["history_count"] = labeled["user_id"].map(sizes)
    median = int(sizes.median())
    chosen = labeled.loc[labeled["history_count"].eq(median)].sort_values(["user_id", "product_id"])
    if chosen.empty:
        chosen = labeled.sort_values(["history_count", "user_id"])
    user_id = str(chosen.iloc[0]["user_id"])
    held_out = str(chosen.iloc[0]["product_id"])
    user_history = history.loc[history["user_id"].astype(str).eq(user_id)]
    measured_user = service.recommend(user_id, user_history, limit=5)
    new_user = service.recommend("evaluation-no-history", None, limit=5)
    new_product_id = _unrated_product(catalog, collaborative)
    new_product = service.similar_products(new_product_id, limit=5) if new_product_id else None
    names = catalog.set_index("product_id")["product_name"]
    response = {
        "note": (
            "The values user_id 25, product_ids 101, 105, and 109, and scores 0.94, 0.87, and 0.82 "
            "are illustrative only. They are not a VEXTRO customer and they are not a measured ranking. "
            "The objects below are computed from Amazon luxury-beauty ratings. "
            "evaluation-no-history is a caller-supplied id with no ratings, not a VEXTRO account."
        ),
        "model_version": "hybrid_v1",
        "recommendation": measured_user,
        "held_out_product_id": held_out,
        "held_out_product_name": None if held_out not in names.index else str(names.loc[held_out]),
        "held_out_in_recommendation": held_out in measured_user["product_ids"],
        "new_user_without_context": new_user,
        "new_product": {
            "product_id": new_product_id,
            "product_name": None
            if new_product_id is None or new_product_id not in names.index
            else str(names.loc[new_product_id]),
            "response": new_product,
        },
    }
    return {
        "response": response,
        "notes": {
            "measured_user_id": user_id,
            "history_count": int(sizes.loc[user_id]),
            "strategy": measured_user["strategy"],
            "held_out_product_id": held_out,
            "held_out_in_recommendation": held_out in measured_user["product_ids"],
            "new_user_strategy": new_user["strategy"],
            "new_product_id": new_product_id,
        },
    }


def _unrated_product(catalog: pd.DataFrame, collaborative: ItemNeighborhood) -> str | None:
    for record in catalog.sort_values("product_id").itertuples(index=False):
        product_id = str(record.product_id)
        description = record.description
        if product_id in collaborative.item_index:
            continue
        if description is None or (isinstance(description, float) and np.isnan(description)):
            continue
        if str(description).strip():
            return product_id
    return None


def _plot(payload: dict[str, object]) -> None:
    metrics = payload["metrics"]
    labels = ["Collaborative", "Content / hybrid", "Popularity", "Cold-start policy"]
    keys = ["collaborative_alpha_0", "content_alpha_1", "popularity", "cold_start_policy"]
    recall = [float(metrics[key]["k_5"]["recall"]) for key in keys]
    ndcg = [float(metrics[key]["k_5"]["ndcg"]) for key in keys]
    positions = np.arange(len(labels))
    width = 0.36
    figure, axis = plt.subplots(figsize=(8.5, 4.5))
    axis.bar(positions - width / 2, recall, width, label="Recall@5")
    axis.bar(positions + width / 2, ndcg, width, label="NDCG@5")
    axis.set_xticks(positions, labels)
    axis.set_ylim(0, max(recall + ndcg + [0.05]) * 1.25)
    axis.set_ylabel("Score")
    axis.set_title("Held-out ranking on luxury-beauty ratings")
    axis.legend()
    figure.tight_layout()
    figure.savefig(FIGURES / "recommendation_metrics.png", dpi=120)
    plt.close(figure)


if __name__ == "__main__":
    run()
