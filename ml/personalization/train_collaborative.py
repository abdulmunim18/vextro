"""Train collaborative models on the public Luxury Beauty ratings.

The cell-phone 5-core file is 169,122,970 bytes. A download from that host
ran at about 10 KB/s, so it was not used. This file has reviewer IDs, star
ratings, and timestamps. It is Amazon.com luxury beauty, not VEXTRO.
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

from personalization.collaborative import (
    NEIGHBORS,
    ExplicitFactorizer,
    ItemNeighborhood,
    PopularityBaseline,
    UserNeighborhood,
    _eligible_ids,
    evaluate_hit_rate,
    evaluate_rating_predictions,
    interaction_sample,
    recommend_for_user,
    save_collaborative_model,
)
from personalization.ratings_data import (
    catalog_from_metadata,
    chronological_holdout,
    explode_reviewer_rows,
    read_table,
)

SOURCE = "amazon_luxury_beauty_2018_5core"
DATASET = "smartcat/Amazon_Luxury_Beauty_2018"
ARTIFACTS = Path(__file__).resolve().parents[1] / "artifacts" / "personalization"
FIGURES = Path(__file__).resolve().parents[1] / "figures"


def run() -> dict[str, object]:
    review_path = Path(
        hf_hub_download(
            DATASET,
            "reviews/train-00000-of-00001.parquet",
            repo_type="dataset",
        )
    )
    metadata_path = Path(
        hf_hub_download(
            DATASET,
            "metadata/train-00000-of-00001.parquet",
            repo_type="dataset",
        )
    )
    ratings = explode_reviewer_rows(read_table(review_path), SOURCE)
    metadata = read_table(metadata_path)
    catalog = catalog_from_metadata(metadata, SOURCE)
    train, test = chronological_holdout(ratings)
    models = [
        PopularityBaseline(),
        ItemNeighborhood(neighbors=NEIGHBORS),
        UserNeighborhood(neighbors=NEIGHBORS),
        ExplicitFactorizer(),
    ]
    fitted = []
    metrics = []
    for model in models:
        model.fit(train)
        rating_metrics = evaluate_rating_predictions(model, test)
        ranking_metrics = evaluate_hit_rate(model, test, catalog)
        metrics.append(
            {
                "model": model.name,
                "rating_prediction": rating_metrics,
                "hit_rate": ranking_metrics,
            }
        )
        fitted.append(model)
        print(model.name, rating_metrics, ranking_metrics["hit_rate"])
    selected = _select(fitted, metrics)
    examples = _examples(selected, train, catalog)
    payload = {
        "source": SOURCE,
        "dataset": DATASET,
        "signal": {
            "kind": "explicit_ratings",
            "values": "Amazon overall stars from 1 to 5",
            "missing": "Unobserved user-product pairs are omitted. They are not zeros.",
            "not_used": "View, click, and purchase weights are not these values. This file has no such events.",
        },
        "split": "Each user's latest rating is the test row when the user has at least two ratings.",
        "counts": _counts(ratings, train, test, catalog),
        "metadata_rows": int(len(metadata)),
        "catalog_products_without_brand": int(catalog["brand"].isna().sum()),
        "rating_counts": {
            str(int(star)): int(count)
            for star, count in ratings["rating"].value_counts().sort_index().items()
        },
        "timestamp_min": str(ratings["timestamp"].min()),
        "timestamp_max": str(ratings["timestamp"].max()),
        "chance_hit_rate_at_5": _chance_hit_rate(train, test, catalog),
        "metrics": metrics,
        "selected_model": selected.name,
        "selection_rule": (
            "Choose the highest hit rate at 5. If two models are within 0.01, "
            "choose the lower RMSE. If still within 0.01 RMSE, choose item-based "
            "collaborative filtering."
        ),
        "cold_start": {
            "new_user": "No collaborative recommendation. The model has no ratings to compare.",
            "new_product": "A product with no training ratings is absent from the model and is not recommended.",
        },
        "examples": examples,
    }
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    FIGURES.mkdir(parents=True, exist_ok=True)
    (ARTIFACTS / "collaborative_metrics.json").write_text(
        json.dumps(payload, indent=2),
        encoding="utf-8",
    )
    save_collaborative_model(selected, ARTIFACTS)
    _plots(train, selected, fitted, catalog, examples)
    return payload


def _select(models: list, metrics: list[dict[str, object]]) -> object:
    def key(item: tuple[object, dict[str, object]]) -> tuple[float, float, int]:
        model, metric = item
        hit = metric["hit_rate"]["hit_rate"]
        rmse = metric["rating_prediction"]["rmse"]
        hit_value = -1.0 if hit is None else float(hit)
        rmse_value = 999.0 if rmse is None else float(rmse)
        item_preference = 0 if model.name == "item_based" else 1
        return (-hit_value, rmse_value, item_preference)

    # Apply the declared tolerance by clustering, rather than a raw sort.
    scored = list(zip(models, metrics, strict=True))
    best_hit = max(float(metric["hit_rate"]["hit_rate"] or -1) for _model, metric in scored)
    close = [
        pair
        for pair in scored
        if float(pair[1]["hit_rate"]["hit_rate"] or -1) >= best_hit - 0.01
    ]
    best_rmse = min(float(metric["rating_prediction"]["rmse"] or 999) for _model, metric in close)
    closer = [
        pair
        for pair in close
        if float(pair[1]["rating_prediction"]["rmse"] or 999) <= best_rmse + 0.01
    ]
    for model, _metric in closer:
        if model.name == "item_based":
            return model
    return min(closer, key=key)[0]


def _examples(model, train: pd.DataFrame, catalog: pd.DataFrame) -> list[dict[str, object]]:
    sizes = train.groupby("user_id").size().sort_values(ascending=False)
    typical = sizes[sizes == int(sizes.median())].index[0]
    busiest = sizes.index[0]
    ordinary = recommend_for_user(model, str(typical), catalog, train, limit=5)
    ordinary["history_source"] = SOURCE
    ordinary["history_count"] = int(sizes.loc[typical])
    ordinary["example_role"] = "median_history"
    active = recommend_for_user(model, str(busiest), catalog, train, limit=5)
    active["history_source"] = SOURCE
    active["history_count"] = int(sizes.loc[busiest])
    active["example_role"] = "most_ratings"
    cold = recommend_for_user(model, "new-user", catalog, train.iloc[0:0], limit=5)
    cold["history_source"] = "none"
    cold["example_role"] = "no_interactions"
    rated = set(train["product_id"].astype(str))
    unseen = catalog.loc[~catalog["product_id"].isin(rated), "product_id"]
    new_product = None if unseen.empty else str(unseen.iloc[0])
    return [
        ordinary,
        active,
        cold,
        {
            "product_id": new_product,
            "in_model": new_product in model.item_index if new_product else False,
            "note": "This catalog product has no training ratings, so collaborative filtering cannot score it.",
        },
    ]


def _chance_hit_rate(train: pd.DataFrame, test: pd.DataFrame, catalog: pd.DataFrame) -> float | None:
    """Expected hit rate if the top 5 were a random eligible training product."""

    candidates = set(train["product_id"].astype(str)) & _eligible_ids(catalog)
    seen = train.groupby("user_id")["product_id"].agg(lambda values: set(values.astype(str)))
    rates = []
    for user in test["user_id"].astype(str):
        pool = len(candidates - seen.get(user, set()))
        if pool:
            rates.append(min(5, pool) / pool)
    if not rates:
        return None
    return round(float(np.mean(rates)), 6)


def _counts(
    ratings: pd.DataFrame,
    train: pd.DataFrame,
    test: pd.DataFrame,
    catalog: pd.DataFrame,
) -> dict[str, int]:
    return {
        "ratings": int(len(ratings)),
        "users": int(ratings["user_id"].nunique()),
        "products_in_ratings": int(ratings["product_id"].nunique()),
        "catalog_products": int(catalog["product_id"].nunique()),
        "train_ratings": int(len(train)),
        "test_ratings": int(len(test)),
        "test_products_in_catalog": int(test["product_id"].isin(set(catalog["product_id"])).sum()),
        "ratings_per_user_median": int(ratings.groupby("user_id").size().median()),
    }


def _plots(
    train: pd.DataFrame,
    selected,
    models: list,
    catalog: pd.DataFrame,
    examples: list[dict[str, object]],
) -> None:
    grid = interaction_sample(train, users=12, products=12)
    figure, axis = plt.subplots(figsize=(10, 6))
    values = grid.to_numpy(dtype=float)
    image = axis.imshow(values, cmap="YlGnBu", vmin=1, vmax=5)
    axis.set_title("Ratings from users who overlap the 12 most frequent products")
    axis.set_xlabel("Product")
    axis.set_ylabel("User")
    axis.set_xticks(range(values.shape[1]))
    axis.set_yticks(range(values.shape[0]))
    axis.set_xticklabels([str(item)[:8] for item in grid.columns], rotation=90, fontsize=7)
    axis.set_yticklabels([str(item)[:8] for item in grid.index], fontsize=7)
    figure.colorbar(image, ax=axis, label="Stars")
    figure.tight_layout()
    figure.savefig(FIGURES / "collaborative_matrix_sample.png", dpi=120)
    plt.close(figure)

    item_model = next(model for model in models if model.name == "item_based")
    user_model = next(model for model in models if model.name == "user_based")
    _similarity_figure(
        item_model,
        train,
        "product_id",
        FIGURES / "collaborative_item_similarity.png",
        "Item similarity among 12 frequently rated products",
    )
    _user_neighbor_figure(user_model, FIGURES / "collaborative_user_similarity.png")
    recommendation = examples[0]
    if not recommendation["recommendations"]:
        return
    names = [str(item["product_name"])[:42] for item in recommendation["recommendations"]]
    counts = [int(item["item_rating_count"]) for item in recommendation["recommendations"]]
    figure, axis = plt.subplots(figsize=(8, 4.2))
    axis.barh(list(reversed(names)), list(reversed(counts)), color="#2f6f4e")
    axis.set_xlabel("People who rated the product")
    predicted = recommendation["recommendations"][0]["score"]
    axis.set_title(f"Top 5 for {recommendation['user_id']} (predicted {predicted})")
    figure.tight_layout()
    figure.savefig(FIGURES / "collaborative_recommendations.png", dpi=120)
    plt.close(figure)


def _similarity_figure(model, ratings: pd.DataFrame, column: str, path: Path, title: str) -> None:
    chosen = ratings.groupby(column).size().sort_values(ascending=False).head(12).index.tolist()
    labels = model.users if column == "user_id" else model.items
    index = model.user_index if column == "user_id" else model.item_index
    matrix = np.full((len(chosen), len(chosen)), np.nan)
    for row, identifier in enumerate(chosen):
        position = index[str(identifier)]
        lookup = {
            labels[int(neighbor)]: float(similarity)
            for neighbor, similarity in zip(
                model.neighbor_index[position],
                model.neighbor_similarity[position],
                strict=True,
            )
        }
        for column_index, other in enumerate(chosen):
            value = lookup.get(str(other))
            if value is not None and value > 0:
                matrix[row, column_index] = value
    figure, axis = plt.subplots(figsize=(8, 6))
    colors = plt.cm.magma.copy()
    colors.set_bad("#f2f2f2")
    finite = matrix[np.isfinite(matrix)]
    high = 1.0 if finite.size == 0 else max(0.01, float(finite.max()))
    image = axis.imshow(matrix, cmap=colors, vmin=0, vmax=high)
    axis.set_title(title)
    short = [str(item)[:10] for item in chosen]
    axis.set_xticks(range(len(chosen)))
    axis.set_yticks(range(len(chosen)))
    axis.set_xticklabels(short, rotation=90, fontsize=7)
    axis.set_yticklabels(short, fontsize=7)
    figure.colorbar(image, ax=axis, label="Cosine")
    figure.tight_layout()
    figure.savefig(path, dpi=120)
    plt.close(figure)


def _user_neighbor_figure(model, path: Path) -> None:
    """Bar chart of one user's stored neighbors.

    The heaviest raters are often absent from one another's top 40, so a
    heatmap of those users is empty. This shows a neighborhood that exists.
    """

    if model.neighbor_similarity.size == 0:
        return
    position = int(np.argmax(model.neighbor_similarity[:, 0]))
    neighbors = model.neighbor_index[position]
    scores = model.neighbor_similarity[position]
    keep = scores > 0
    neighbors = neighbors[keep][:12]
    scores = scores[keep][:12]
    labels = [model.users[int(item)] for item in neighbors]
    shared = 0
    if model._raw is not None and len(neighbors):
        focus = set(model._raw.getrow(position).indices.tolist())
        other = set(model._raw.getrow(int(neighbors[0])).indices.tolist())
        shared = len(focus & other)
    figure, axis = plt.subplots(figsize=(8, 4.8))
    axis.barh(list(reversed(labels)), list(reversed(scores.tolist())), color="#3d4c7a")
    axis.set_xlabel("Cosine of mean-centered ratings")
    axis.set_title(
        f"Nearest users to {model.users[position]}\n"
        f"Closest pair shares {shared} ratings"
    )
    figure.tight_layout()
    figure.savefig(path, dpi=120)
    plt.close(figure)


if __name__ == "__main__":
    run()
