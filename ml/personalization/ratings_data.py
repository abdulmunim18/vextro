"""Turn nested Amazon review rows into one rating per user and product.

The value in the matrix is the explicit star rating. A missing pair is not
written as zero. Reviewer display names are not user ids.
"""

from __future__ import annotations

import html
from pathlib import Path

import numpy as np
import pandas as pd

from personalization.prepare import PersonalizationDataError

RATING_COLUMNS = ("user_id", "product_id", "rating", "timestamp", "source")


def explode_reviewer_rows(frame: pd.DataFrame, source: str) -> pd.DataFrame:
    """Expand one row per reviewer into one row per rating."""

    required = {"reviewerID", "asin", "overall", "reviewTime"}
    missing = required - set(frame.columns)
    if missing:
        raise PersonalizationDataError(
            "The review table is missing: " + ", ".join(sorted(missing))
        )
    rows: list[dict[str, object]] = []
    for record in frame.to_dict("records"):
        user_id = _text(record.get("reviewerID"))
        products = _sequence(record.get("asin"))
        ratings = _sequence(record.get("overall"))
        timestamps = _sequence(record.get("reviewTime"))
        if user_id is None:
            continue
        if not (len(products) == len(ratings) == len(timestamps)):
            raise PersonalizationDataError(
                f"Reviewer {user_id} has mismatched rating fields."
            )
        for product, rating, timestamp in zip(products, ratings, timestamps, strict=True):
            product_id = _text(product)
            stars = _stars(rating)
            moment = _time(timestamp)
            if product_id is None or stars is None or moment is None:
                continue
            rows.append(
                {
                    "user_id": user_id,
                    "product_id": product_id,
                    "rating": stars,
                    "timestamp": moment,
                    "source": source,
                }
            )
    ratings_frame = pd.DataFrame(rows, columns=list(RATING_COLUMNS))
    if ratings_frame.empty:
        return ratings_frame
    ratings_frame = ratings_frame.sort_values(
        ["user_id", "product_id", "timestamp"],
        kind="mergesort",
    )
    return (
        ratings_frame.drop_duplicates(["user_id", "product_id"], keep="last")
        .sort_values(["user_id", "timestamp", "product_id"], kind="mergesort")
        .reset_index(drop=True)
    )


def catalog_from_metadata(frame: pd.DataFrame, source: str) -> pd.DataFrame:
    """Keep the fields needed to name a product and apply eligibility rules."""

    rows: list[dict[str, object]] = []
    for record in frame.to_dict("records"):
        product_id = _text(record.get("asin"))
        name = _text(record.get("title"))
        if product_id is None or name is None:
            continue
        rows.append(
            {
                "product_id": product_id,
                "product_name": name,
                "brand": _text(record.get("brand")),
                "category": _category(record),
                "description": _paragraph(record.get("description")),
                "source": source,
            }
        )
    catalog = pd.DataFrame(
        rows,
        columns=["product_id", "product_name", "brand", "category", "description", "source"],
    )
    if catalog.empty:
        return catalog
    return catalog.drop_duplicates("product_id").sort_values("product_id").reset_index(drop=True)


def read_table(path: Path) -> pd.DataFrame:
    return pd.read_parquet(path)


def chronological_holdout(ratings: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Hold out each user's latest rating.

    Users with one rating stay in training. Their single rating is not used
    as a test label, because the model would then have no earlier rating.
    """

    if ratings.empty:
        empty = ratings.copy()
        return empty, empty
    ordered = ratings.sort_values(
        ["user_id", "timestamp", "product_id"],
        kind="mergesort",
    )
    counts = ordered.groupby("user_id")["product_id"].transform("size")
    latest = ordered.groupby("user_id", sort=False).tail(1)
    test = latest.loc[counts.loc[latest.index] >= 2].copy()
    train = ordered.drop(index=test.index).reset_index(drop=True)
    return train.reset_index(drop=True), test.reset_index(drop=True)


def chronological_splits(
    ratings: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Split each user's ratings by time into train, validation, and test.

    The latest rating is the test row when the user has at least two ratings.
    The rating before that is the validation row when the user has at least
    three. Earlier ratings stay in training. Users with one rating are
    training only.
    """

    train_and_validation, test = chronological_holdout(ratings)
    if train_and_validation.empty:
        empty = train_and_validation.copy()
        return empty, empty, test
    ordered = train_and_validation.sort_values(
        ["user_id", "timestamp", "product_id"],
        kind="mergesort",
    )
    counts = ordered.groupby("user_id")["product_id"].transform("size")
    latest = ordered.groupby("user_id", sort=False).tail(1)
    validation = latest.loc[counts.loc[latest.index] >= 2].copy()
    train = ordered.drop(index=validation.index).reset_index(drop=True)
    return train.reset_index(drop=True), validation.reset_index(drop=True), test.reset_index(drop=True)


def _sequence(value: object) -> list[object]:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return []
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def _text(value: object) -> str | None:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    if isinstance(value, np.ndarray):
        if value.size == 0:
            return None
        value = value.reshape(-1)[0]
    text = html.unescape(str(value)).strip()
    return text or None


def _stars(value: object) -> float | None:
    try:
        stars = float(value)
    except (TypeError, ValueError):
        return None
    if not stars.is_integer() or stars < 1 or stars > 5:
        return None
    return stars


def _time(value: object) -> pd.Timestamp | None:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    moment = pd.Timestamp(value)
    if pd.isna(moment):
        return None
    if moment.tzinfo is None:
        return moment.tz_localize("UTC")
    return moment.tz_convert("UTC")


def _paragraph(value: object) -> str | None:
    parts = _sequence(value)
    texts = [text for part in parts if (text := _text(part))]
    if not texts:
        return None
    return " ".join(texts)


def _category(record: dict[str, object]) -> str | None:
    main = _text(record.get("main_cat"))
    if main is not None:
        return main
    categories = _sequence(record.get("category"))
    for item in categories:
        text = _text(item)
        if text is not None:
            return text
    return None
