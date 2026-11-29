"""Figures for the cell-phone review preparation."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

RATING_ORDER = [1, 2, 3, 4, 5]
LABEL_ORDER = ["negative", "neutral", "positive"]
SPLIT_ORDER = ["train", "validation", "test"]


def save_review_figures(
    prepared: pd.DataFrame,
    figure_dir: Path,
) -> dict[str, str]:
    """Write the inspection figures and return their paths."""

    figure_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "rating": figure_dir / "sentiment_rating_distribution.png",
        "labels": figure_dir / "sentiment_label_distribution.png",
        "length": figure_dir / "sentiment_review_length.png",
        "coverage": figure_dir / "sentiment_product_coverage.png",
        "language": figure_dir / "sentiment_language_distribution.png",
        "splits": figure_dir / "sentiment_split_labels.png",
    }
    _bar(
        paths["rating"],
        [str(rating) for rating in RATING_ORDER],
        [int((prepared["rating"] == rating).sum()) for rating in RATING_ORDER],
        "Star rating",
        "Reviews",
        "Star ratings in the cleaned reviews",
    )
    _bar(
        paths["labels"],
        LABEL_ORDER,
        [int((prepared["sentiment_label"] == label).sum()) for label in LABEL_ORDER],
        "Weak label",
        "Reviews",
        "Weak labels derived from the star rating",
    )
    words = prepared["model_text"].str.split().str.len()
    upper = float(words.quantile(0.99))
    figure, axis = plt.subplots(figsize=(8, 4.5))
    axis.hist(words.clip(upper=upper), bins=40, color="#1f4e79")
    axis.set_xlabel(f"Words in the cleaned review (bars stop at the 99th percentile, {upper:.0f})")
    axis.set_ylabel("Reviews")
    axis.set_title("Cleaned review length")
    figure.tight_layout()
    figure.savefig(paths["length"], dpi=140)
    plt.close(figure)

    coverage = prepared.groupby("product_id").size()
    coverage_upper = float(coverage.quantile(0.99))
    figure, axis = plt.subplots(figsize=(8, 4.5))
    axis.hist(coverage.clip(upper=coverage_upper), bins=30, color="#1f4e79")
    axis.set_xlabel(
        "Reviews per product (bars stop at the 99th percentile, "
        f"{coverage_upper:.0f})"
    )
    axis.set_ylabel("Products")
    axis.set_title("Product coverage in the cleaned reviews")
    figure.tight_layout()
    figure.savefig(paths["coverage"], dpi=140)
    plt.close(figure)

    languages = prepared["language"].value_counts().head(8)
    _bar(
        paths["language"],
        [str(name) for name in languages.index],
        [int(value) for value in languages],
        "langdetect language code",
        "Reviews",
        "Most common detected languages",
    )

    modeling = prepared.loc[prepared["split"].isin(SPLIT_ORDER)]
    counts = (
        modeling.groupby(["split", "sentiment_label"]).size().unstack(fill_value=0)
    )
    counts = counts.reindex(index=SPLIT_ORDER, columns=LABEL_ORDER, fill_value=0)
    figure, axis = plt.subplots(figsize=(8, 4.5))
    counts.plot(kind="bar", ax=axis, color=["#9b2c2c", "#b7791f", "#276749"])
    axis.set_xlabel("Split")
    axis.set_ylabel("Reviews")
    axis.set_title("Weak labels in each product-grouped split")
    axis.tick_params(axis="x", rotation=0)
    figure.tight_layout()
    figure.savefig(paths["splits"], dpi=140)
    plt.close(figure)
    return {name: str(path) for name, path in paths.items()}


def _bar(
    path: Path,
    labels: list[str],
    values: list[int],
    xlabel: str,
    ylabel: str,
    title: str,
) -> None:
    figure, axis = plt.subplots(figsize=(8, 4.5))
    axis.bar(labels, values, color="#1f4e79")
    axis.set_xlabel(xlabel)
    axis.set_ylabel(ylabel)
    axis.set_title(title)
    figure.tight_layout()
    figure.savefig(path, dpi=140)
    plt.close(figure)
