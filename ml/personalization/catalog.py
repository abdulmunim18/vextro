"""Load the public cell-phone catalog into the product feature table.

The file has a title, a brand, and a price. It has no description and no
specifications. Those fields stay empty. Every row is a cell phone, so the
category is the dataset label rather than a per-product category.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from personalization.prepare import _price
from personalization.schema import PRODUCT_COLUMNS

CELL_PHONE_ITEMS = (
    Path(__file__).resolve().parents[1] / "datasets" / "amazon_cell_phones" / "items.csv"
)
CELL_PHONE_SOURCE = "amazon_cell_phones_public_catalog"
CELL_PHONE_CATEGORY = "Cell Phones"


def products_from_cell_phone_items(frame: pd.DataFrame) -> pd.DataFrame:
    """Map the measured items file. A missing title is not a product."""

    rows: list[dict[str, object]] = []
    for record in frame.to_dict("records"):
        product_id = _clean(record.get("asin"))
        name = _clean(record.get("title"))
        if product_id is None or name is None:
            continue
        price = _lowest_price(record.get("prices"))
        rows.append(
            {
                "product_id": product_id,
                "product_name": name,
                "category": CELL_PHONE_CATEGORY,
                "brand": _clean(record.get("brand")),
                "description": None,
                "specifications": None,
                "price": price,
                "currency": "USD" if price is not None else None,
                "source": CELL_PHONE_SOURCE,
            }
        )
    products = pd.DataFrame(rows, columns=list(PRODUCT_COLUMNS))
    if products.empty:
        return products
    return products.drop_duplicates("product_id").sort_values("product_id").reset_index(drop=True)


def load_cell_phone_products(path: Path = CELL_PHONE_ITEMS) -> pd.DataFrame:
    return products_from_cell_phone_items(pd.read_csv(path))


def _lowest_price(value: object) -> float | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    prices = [parsed for part in str(value).split(",") if (parsed := _price(part)) is not None]
    positive = [price for price in prices if price > 0]
    if not positive:
        return None
    return min(positive)


def _clean(value: object) -> str | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    return text or None
