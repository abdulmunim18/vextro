"""Build product and interaction tables from real records.

Amazon reviews are a public demonstration source. A review is stored as a
review, and a source flag of verified purchase is stored as a verified
purchase. This module does not invent views, clicks, searches, wishlist
adds, or cart events.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping, Sequence
from pathlib import Path

import pandas as pd

from personalization.schema import (
    INTERACTION_COLUMNS,
    PRODUCT_COLUMNS,
    PUBLIC_SOURCE,
    PURCHASE_INTERACTION,
    REVIEW_INTERACTION,
    VIEW_INTERACTION,
)

PRICE_PATTERN = re.compile(r"^\$?\s*([0-9]{1,3}(?:,[0-9]{3})*|[0-9]+)(?:\.([0-9]{1,2}))?\s*$")
MISSING_PRICE = {"", "none", "null", "nan"}


class PersonalizationDataError(ValueError):
    """The requested records cannot be prepared without inventing behavior."""


def products_from_amazon_metadata(records: Sequence[Mapping[str, object]]) -> pd.DataFrame:
    """Map Amazon 2023 item metadata into the product feature table."""

    rows: list[dict[str, object]] = []
    for record in records:
        product_id = _text(record.get("parent_asin")) or _text(record.get("asin"))
        name = _text(record.get("title"))
        if product_id is None or name is None:
            continue
        price = _price(record.get("price"))
        rows.append(
            {
                "product_id": product_id,
                "product_name": name,
                "category": _category(record),
                "brand": _text(record.get("store")),
                "description": _description(record.get("description")),
                "specifications": _specifications(record),
                "price": price,
                "currency": "USD" if price is not None else None,
                "source": PUBLIC_SOURCE,
            }
        )
    frame = pd.DataFrame(rows, columns=list(PRODUCT_COLUMNS))
    if frame.empty:
        return frame
    merged = [
        _merge_product_rows(list(group.to_dict("records")))
        for _, group in frame.groupby("product_id", sort=True)
    ]
    return pd.DataFrame(merged, columns=list(PRODUCT_COLUMNS))


def interactions_from_amazon_reviews(
    records: Sequence[Mapping[str, object]],
) -> pd.DataFrame:
    """Map Amazon reviews to user-item events. Display names are not user ids."""

    rows: list[dict[str, object]] = []
    for record in records:
        user_id = _text(record.get("user_id"))
        product_id = _text(record.get("parent_asin")) or _text(record.get("asin"))
        timestamp = _timestamp(record.get("timestamp"))
        if user_id is None or product_id is None or timestamp is None:
            continue
        verified = record.get("verified_purchase") is True
        rows.append(
            {
                "user_id": user_id,
                "product_id": product_id,
                "interaction_type": PURCHASE_INTERACTION if verified else REVIEW_INTERACTION,
                "timestamp": timestamp,
                "source": PUBLIC_SOURCE,
            }
        )
    frame = pd.DataFrame(rows, columns=list(INTERACTION_COLUMNS))
    if frame.empty:
        return frame
    frame = frame.drop_duplicates(
        ["user_id", "product_id", "interaction_type", "timestamp"]
    )
    return frame.sort_values(["timestamp", "user_id", "product_id"]).reset_index(drop=True)


def interaction_coordinates(interactions: pd.DataFrame) -> dict[str, object]:
    """Return the user-item counts as a coordinate matrix.

    The coordinate form is the sparse matrix. A dense matrix is not built.
    """

    _require_interaction_columns(interactions)
    if interactions.empty:
        return {
            "format": "coordinate",
            "users": [],
            "products": [],
            "rows": [],
            "columns": [],
            "values": [],
            "density": None,
        }
    counts = interactions.groupby(["user_id", "product_id"], sort=True).size()
    users = sorted(set(counts.index.get_level_values(0)))
    products = sorted(set(counts.index.get_level_values(1)))
    user_index = {user: index for index, user in enumerate(users)}
    product_index = {product: index for index, product in enumerate(products)}
    rows: list[int] = []
    columns: list[int] = []
    values: list[int] = []
    for (user, product), value in counts.items():
        rows.append(user_index[user])
        columns.append(product_index[product])
        values.append(int(value))
    density = len(values) / (len(users) * len(products))
    return {
        "format": "coordinate",
        "users": users,
        "products": products,
        "rows": rows,
        "columns": columns,
        "values": values,
        "density": density,
    }


def analyze_interactions(
    interactions: pd.DataFrame,
    products: pd.DataFrame | None = None,
) -> dict[str, object]:
    """Summarize observed events. Missing event types stay empty."""

    _require_interaction_columns(interactions)
    if products is not None and "product_id" not in products.columns:
        raise PersonalizationDataError("The product table needs product_id.")
    type_counts = {
        str(label): int(count)
        for label, count in interactions["interaction_type"].value_counts().items()
    }
    view_counts = _ranked(interactions, VIEW_INTERACTION)
    purchase_counts = _ranked(interactions, PURCHASE_INTERACTION)
    if interactions.empty:
        per_user = pd.Series(dtype="int64")
    else:
        per_user = interactions.groupby("user_id").size()
    pairs = (
        0
        if interactions.empty
        else int(interactions.groupby(["user_id", "product_id"]).ngroups)
    )
    users = int(per_user.shape[0])
    products_seen = 0 if interactions.empty else int(interactions["product_id"].nunique())
    density = None if users == 0 or products_seen == 0 else pairs / (users * products_seen)
    catalog_count = None if products is None else int(products["product_id"].nunique())
    untouched = None
    if products is not None:
        seen = set() if interactions.empty else set(interactions["product_id"])
        untouched = int((~products["product_id"].isin(seen)).sum())
    one_interaction = int((per_user == 1).sum()) if users else 0
    return {
        "users": users,
        "products_in_interactions": products_seen,
        "catalog_products": catalog_count,
        "catalog_products_without_interactions": untouched,
        "interactions": int(len(interactions)),
        "unique_user_product_pairs": pairs,
        "interaction_distribution": type_counts,
        "interactions_per_user": {
            "minimum": None if users == 0 else int(per_user.min()),
            "median": None if users == 0 else float(per_user.median()),
            "maximum": None if users == 0 else int(per_user.max()),
            "users_with_one_interaction": one_interaction,
        },
        "density": density,
        "sparsity": None if density is None else 1.0 - density,
        "most_viewed": view_counts,
        "most_purchased": purchase_counts,
        "view_events_present": VIEW_INTERACTION in type_counts,
        "purchase_events_present": PURCHASE_INTERACTION in type_counts,
    }


def prepare_public_files(review_path: Path, metadata_path: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Prepare local Amazon JSONL files. Missing files are not replaced."""

    missing = [path for path in (review_path, metadata_path) if not path.is_file()]
    if missing:
        names = ", ".join(str(path) for path in missing)
        raise PersonalizationDataError(
            "The public Amazon files are not on disk "
            f"({names}). No synthetic user activity was created."
        )
    reviews = [_json_line(line) for line in review_path.read_text(encoding="utf-8").splitlines() if line]
    metadata = [_json_line(line) for line in metadata_path.read_text(encoding="utf-8").splitlines() if line]
    return products_from_amazon_metadata(metadata), interactions_from_amazon_reviews(reviews)


def _ranked(interactions: pd.DataFrame, interaction_type: str) -> list[dict[str, object]]:
    selected = interactions.loc[interactions["interaction_type"] == interaction_type]
    if selected.empty:
        return []
    counts = selected.groupby("product_id").size().sort_values(ascending=False)
    return [
        {"product_id": str(product_id), "count": int(count)}
        for product_id, count in counts.head(5).items()
    ]


def _require_interaction_columns(interactions: pd.DataFrame) -> None:
    missing = [column for column in INTERACTION_COLUMNS if column not in interactions.columns]
    if missing:
        raise PersonalizationDataError(
            "The interaction table is missing: " + ", ".join(missing)
        )


def _json_line(line: str) -> dict[str, object]:
    value = json.loads(line)
    if not isinstance(value, dict):
        raise PersonalizationDataError("Each JSONL row must be an object.")
    return value


def _merge_product_rows(rows: list[dict[str, object]]) -> dict[str, object]:
    merged = dict(rows[0])
    for row in rows[1:]:
        for column in ("product_name", "category", "brand", "description"):
            if _text(merged[column]) is None and _text(row[column]) is not None:
                merged[column] = row[column]
        if _specifications_empty(str(merged["specifications"])) and not _specifications_empty(
            str(row["specifications"])
        ):
            merged["specifications"] = row["specifications"]
        if _missing_price(merged["price"]) and not _missing_price(row["price"]):
            merged["price"] = row["price"]
            merged["currency"] = row["currency"]
    return merged


def _specifications_empty(value: str) -> bool:
    return value == json.dumps({"details": {}, "features": []}, sort_keys=True)


def _text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _category(record: Mapping[str, object]) -> str | None:
    main = _text(record.get("main_category"))
    if main is not None:
        return main
    categories = record.get("categories")
    if isinstance(categories, list):
        for item in categories:
            text = _text(item)
            if text is not None:
                return text
    return None


def _description(value: object) -> str | None:
    if isinstance(value, list):
        parts = [text for item in value if (text := _text(item)) is not None]
        return " ".join(parts) or None
    return _text(value)


def _specifications(record: Mapping[str, object]) -> str:
    features = record.get("features")
    details = record.get("details")
    payload = {
        "features": features if isinstance(features, list) else [],
        "details": details if isinstance(details, dict) else {},
    }
    return json.dumps(payload, sort_keys=True)


def _missing_price(value: object) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value))


def _price(value: object) -> float | None:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    text = str(value).strip()
    if text.lower() in MISSING_PRICE:
        return None
    match = PRICE_PATTERN.fullmatch(text)
    if match is None:
        return None
    return float(match.group(1).replace(",", "") + "." + (match.group(2) or "0"))


def _timestamp(value: object) -> pd.Timestamp | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text or not text.lstrip("-").isdigit():
            return None
        number = int(text)
    elif isinstance(value, int):
        number = value
    elif isinstance(value, float) and value.is_integer():
        number = int(value)
    else:
        return None
    if number <= 0:
        return None
    unit = "ms" if number >= 10**12 else "s"
    try:
        return pd.to_datetime(number, unit=unit, utc=True)
    except (ValueError, OverflowError, pd.errors.OutOfBoundsDatetime):
        return None
