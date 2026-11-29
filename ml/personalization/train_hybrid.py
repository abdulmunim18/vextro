"""Tune and evaluate the hybrid recommender on luxury-beauty ratings.

The cell-phone content model stays where it is. Its product ids do not
match this collaborative model, so the content scores here are a new TF-IDF
index on the beauty titles and descriptions.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from huggingface_hub import hf_hub_download

from personalization.collaborative import NEIGHBORS, ItemNeighborhood, _eligible_ids
from personalization.content import ContentIndex
from personalization.hybrid import (
    ALPHAS,
    NORMALIZATIONS,
    HybridRecommender,
    as_reviews,
    choose_configuration,
    sweep_hit_rates,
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
PHONE_ITEMS = Path(__file__).resolve().parents[1] / "datasets" / "amazon_cell_phones" / "items.csv"


def run() -> dict[str, object]:
    review_path = Path(
        hf_hub_download(DATASET, "reviews/train-00000-of-00001.parquet", repo_type="dataset")
    )
    metadata_path = Path(
        hf_hub_download(DATASET, "metadata/train-00000-of-00001.parquet", repo_type="dataset")
    )
    ratings = as_reviews(explode_reviewer_rows(read_table(review_path), SOURCE))
    catalog = catalog_from_metadata(read_table(metadata_path), SOURCE)
    train, validation, test = chronological_splits(ratings)
    print("split", len(train), len(validation), len(test))
    print("fitting content")
    content = ContentIndex(catalog)
    content.fit(build_neighbors=False)
    if content.vectorizer is None:
        raise RuntimeError("The content index did not fit a vectorizer.")
    print(
        "content products",
        len(content.indexed_product_ids()),
        "terms",
        len(content.vectorizer.vocabulary_),
    )
    validation_model = ItemNeighborhood(neighbors=NEIGHBORS).fit(train)
    print("validation model", len(validation_model.users), len(validation_model.items))
    eligible = _eligible_ids(catalog)
    sweep = sweep_hit_rates(
        _cases(
            HybridRecommender(content, validation_model),
            _histories(train),
            validation,
            catalog,
            eligible,
        )
    )
    selected = choose_configuration(sweep)
    print("selected", selected)
    test_model = ItemNeighborhood(neighbors=NEIGHBORS).fit(pd.concat([train, validation], ignore_index=True))
    print("test model", len(test_model.users), len(test_model.items))
    final = HybridRecommender(
        content,
        test_model,
        alpha=float(selected["alpha"]),
        normalization=str(selected["normalization"]),
    )
    raw_comparison = sweep_hit_rates(
        _cases(
            final,
            _histories(pd.concat([train, validation], ignore_index=True)),
            test,
            catalog,
            eligible,
        ),
        alphas=tuple(dict.fromkeys((0.0, float(selected["alpha"]), 1.0))),
        normalizations=(str(selected["normalization"]),),
    )
    by_alpha = {float(row["alpha"]): row for row in raw_comparison}
    comparison = []
    for alpha, name in (
        (0.0, "collaborative"),
        (float(selected["alpha"]), "hybrid"),
        (1.0, "content"),
    ):
        row = dict(by_alpha[alpha])
        row["model"] = name
        comparison.append(row)
        print(name, row["hit_rate"], row["hits"])
    examples = _examples(final, train, validation, test, catalog, eligible)
    payload = {
        "source": SOURCE,
        "dataset": DATASET,
        "catalogs": {
            "content_method": "The same TF-IDF content index, fit on luxury-beauty titles and descriptions.",
            "collaborative_method": "Item-based cosine neighborhood, the model selected for these ratings.",
            "cell_phone_id_overlap": _phone_overlap(catalog),
            "note": "Cell-phone content scores are not blended with these ratings. The product ids are a different catalog.",
        },
        "signal": {
            "content": "TF-IDF cosine of title, brand, and description. A 1 or 2 star rating does not enter the profile. A 3 star rating keeps half of the review weight. A 4 or 5 keeps the full review weight.",
            "collaborative": "Explicit stars from 1 to 5. Missing ratings stay missing inside that model.",
            "hybrid": "alpha * normalized content + (1 - alpha) * normalized collaborative. A model with no score contributes 0. That 0 is not a stored rating.",
        },
        "split": "Latest rating is test when the user has at least two ratings. The rating before that is validation when the user has at least three.",
        "counts": {
            "train_ratings": int(len(train)),
            "validation_ratings": int(len(validation)),
            "test_ratings": int(len(test)),
            "catalog_products": int(catalog["product_id"].nunique()),
            "content_products": int(len(content.indexed_product_ids())),
            "content_terms": int(len(content.vectorizer.vocabulary_)),
            "descriptions_present": int(catalog["description"].notna().sum()),
        },
        "normalization_reason": (
            "rating_scale maps cosine into 0-1 and stars from 1-5 into 0-1. "
            "user_minmax and user_rank rescale each user by the other candidates. "
            "The validation hit rate chooses among them."
        ),
        "selection_rule": (
            "Highest validation hit rate at 5. If a rating-scale setting is within 0.01, "
            "choose that, because it uses the star scale and does not depend on the other candidates. "
            "If the hit rates are still equal, keep the smaller alpha."
        ),
        "validation": sweep,
        "selected": selected,
        "test_comparison": comparison,
        "examples": examples,
    }
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    FIGURES.mkdir(parents=True, exist_ok=True)
    (ARTIFACTS / "hybrid_metrics.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    _plot(sweep, selected)
    return payload


def _cases(
    recommender: HybridRecommender,
    histories: dict[str, pd.DataFrame],
    labels: pd.DataFrame,
    catalog: pd.DataFrame,
    eligible: set[str],
):
    empty = labels.iloc[0:0]
    for index, record in enumerate(labels.itertuples(index=False), start=1):
        product_id = str(record.product_id)
        if product_id not in eligible:
            continue
        user_id = str(record.user_id)
        channels = recommender.candidate_channels(user_id, catalog, histories.get(user_id, empty))
        yield {
            "product_ids": channels["product_ids"],
            "content": channels["content"],
            "collaborative": channels["collaborative"],
            "evidence": channels["evidence"],
            "counts": channels["counts"],
            "target": product_id,
        }
        if index % 1000 == 0:
            print("scored", index)


def _histories(ratings: pd.DataFrame) -> dict[str, pd.DataFrame]:
    return {str(user): frame for user, frame in ratings.groupby("user_id", sort=False)}


def _examples(
    recommender: HybridRecommender,
    train: pd.DataFrame,
    validation: pd.DataFrame,
    test: pd.DataFrame,
    catalog: pd.DataFrame,
    eligible: set[str],
) -> list[dict[str, object]]:
    history = pd.concat([train, validation], ignore_index=True)
    sizes = history.groupby("user_id").size()
    labeled = test.loc[test["product_id"].astype(str).isin(eligible)].copy()
    labeled["history_count"] = labeled["user_id"].map(sizes)
    median = int(sizes.median())
    chosen = labeled.loc[labeled["history_count"].eq(median)].sort_values(["user_id", "product_id"])
    if chosen.empty:
        chosen = labeled.sort_values("history_count")
    user_id = str(chosen.iloc[0]["user_id"])
    held = chosen.iloc[0]
    user_history = history.loc[history["user_id"].eq(user_id)]
    original_alpha = recommender.alpha
    lists = {}
    for alpha, name in (
        (0.0, "collaborative"),
        (1.0, "content"),
        (original_alpha, "hybrid"),
    ):
        recommender.alpha = alpha
        recommendation = recommender.recommend(user_id, catalog, user_history, limit=5)
        identifiers = [item["product_id"] for item in recommendation["recommendations"]]
        lists[name] = {
            "recommendations": recommendation["recommendations"],
            "held_out_in_top_5": str(held["product_id"]) in identifiers,
        }
    recommender.alpha = original_alpha
    cold = recommender.recommend("new-user", catalog, history.iloc[0:0], limit=5)
    names = catalog.set_index("product_id")["product_name"]
    return [
        {
            "example_role": "median_history",
            "user_id": user_id,
            "history_count": int(sizes.loc[user_id]),
            "held_out_product_id": str(held["product_id"]),
            "held_out_product_name": None if str(held["product_id"]) not in names.index else names.loc[str(held["product_id"])],
            "held_out_rating": float(held["rating"]),
            "lists": lists,
        },
        {
            "example_role": "no_interactions",
            "user_id": cold["user_id"],
            "profile_status": cold["profile_status"],
            "cold_start": cold["cold_start"],
            "recommendations": cold["recommendations"],
        },
    ]


def _phone_overlap(catalog: pd.DataFrame) -> int | None:
    if not PHONE_ITEMS.exists():
        return None
    phones = pd.read_csv(PHONE_ITEMS, usecols=["asin"])
    return int(len(set(phones["asin"].astype(str)) & set(catalog["product_id"].astype(str))))


def _plot(sweep: list[dict[str, object]], selected: dict[str, object]) -> None:
    figure, axis = plt.subplots(figsize=(8, 4.5))
    for normalization in NORMALIZATIONS:
        rows = [row for row in sweep if row["normalization"] == normalization]
        axis.plot(
            [float(row["alpha"]) for row in rows],
            [float(row["hit_rate"]) for row in rows],
            marker="o",
            label=str(normalization),
        )
    axis.scatter(
        [float(selected["alpha"])],
        [float(selected["hit_rate"])],
        s=80,
        color="black",
        zorder=3,
        label="selected",
    )
    axis.set_xlabel("Alpha (content weight)")
    axis.set_ylabel("Validation hit rate at 5")
    axis.set_title("Hybrid weight on the validation split")
    axis.legend()
    figure.tight_layout()
    figure.savefig(FIGURES / "hybrid_alpha.png", dpi=120)
    plt.close(figure)


if __name__ == "__main__":
    run()
