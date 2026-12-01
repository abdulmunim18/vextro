"""Dynamic catalog vocabulary used by the shopping assistant.

The assistant must not carry a second, stale copy of VEXTRO's taxonomy.  This
module turns active leaf categories and their stored attribute keys into a
small runtime vocabulary for deterministic parsing and optional model-backed
query understanding.  A newly added category is therefore discoverable as
soon as it exists in the catalog.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Iterable

from app.models.category import Category
from app.services.category_profiles import PROFILES


# Helpful shopper vocabulary that is not necessarily present in the formal
# category name.  Exact names/slugs are always derived automatically, so this
# map is only an enhancement for common colloquial wording.
KNOWN_CATEGORY_ALIASES: dict[str, tuple[str, ...]] = {
    "mobile-phones": ("phone", "phones", "mobile", "mobiles", "smartphone", "smartphones"),
    "tablets": ("tablet", "tab", "ipad"),
    "laptops": ("laptop", "notebook", "macbook"),
    "smart-watches": ("watch", "watches", "smartwatch", "wearable", "wearables"),
    "audio-and-earbuds": (
        "audio",
        "earbud",
        "earbuds",
        "earphone",
        "earphones",
        "headphone",
        "headphones",
        "headset",
        "headsets",
        "handsfree",
    ),
    "power-banks": ("power bank", "powerbank"),
    "mobile-accessories": ("mobile accessory", "mobile accessories", "phone accessory"),
    "air-conditioners": ("ac", "air conditioner", "air conditioners", "split ac"),
    "televisions": ("tv", "tvs", "television", "televisions", "led tv", "smart tv"),
    "refrigerators": ("fridge", "fridges", "refrigerator", "refrigerators", "freezer", "freezers"),
    "washing-machines": ("washer", "washers", "washing machine", "washing machines", "dryer", "dryers"),
    "microwave-ovens": ("microwave", "microwaves", "microwave oven", "microwave ovens"),
}


COMMON_FILTER_ATTRIBUTES = (
    "brand",
    "price",
    "rating",
    "ram_gb",
    "storage_gb",
    "color",
    "condition",
)

ATTRIBUTE_ALIASES: dict[str, str] = {
    "ram": "ram_gb",
    "memory": "ram_gb",
    "rom": "storage_gb",
    "storage": "storage_gb",
    "screen": "screen_in",
    "display": "screen_in",
    "screen_size": "screen_in",
    "display_size": "screen_in",
    "gpu": "graphics",
    "graphic_card": "graphics",
    "graphics_card": "graphics",
    "chipset": "processor",
    "cpu": "processor",
}


def normalize_catalog_text(value: object) -> str:
    """Normalize shopper/catalog wording for conservative alias matching."""

    return " ".join(re.findall(r"[a-z0-9]+", str(value or "").lower()))


def normalize_attribute_name(value: object) -> str:
    normalized = re.sub(
        r"[^a-z0-9]+", "_", str(value or "").strip().lower()
    ).strip("_")
    return ATTRIBUTE_ALIASES.get(normalized, normalized)


def extract_local_attribute_filters(
    message: str,
    *,
    category_slug: str | None,
) -> tuple[list[dict[str, str]], list[str], str | None]:
    """Extract common high-confidence constraints when no model is available."""

    normalized = message.lower()
    filters: list[dict[str, str]] = []
    requested_fields: list[str] = []

    def add_filter(
        attribute: str,
        value: object,
        operator: str = "eq",
        unit: str | None = None,
    ) -> None:
        item = {
            "attribute": normalize_attribute_name(attribute),
            "operator": operator,
            "value": str(value),
        }
        if unit:
            item["unit"] = unit
        if item not in filters:
            filters.append(item)

    graphics = re.search(r"\b((?:rtx|gtx|rx)\s*\d{3,4}(?:\s*ti)?)\b", normalized)
    if graphics:
        add_filter("graphics", graphics.group(1).upper(), "contains")
        requested_fields.append("graphics")

    screen = re.search(
        r"\b(\d{1,3}(?:\.\d{1,2})?)\s*(?:inch|inches|\"|”|″)\b",
        normalized,
    )
    if screen:
        add_filter("screen_in", screen.group(1), "eq", "inch")
        requested_fields.append("screen_in")

    case_size = re.search(r"\b(\d{2})\s*mm\b", normalized)
    if case_size and category_slug == "smart-watches":
        add_filter("case_size_mm", case_size.group(1), "eq", "mm")
        requested_fields.append("case_size_mm")

    capacity = re.search(
        r"\b(\d+(?:\.\d+)?)\s*(ton|tons|kg|kgs|kilogram|litre|litres|liter|liters|ltr)\b",
        normalized,
    )
    if capacity:
        unit = capacity.group(2)
        canonical_unit = (
            "ton"
            if unit.startswith("ton")
            else "kg"
            if unit in {"kg", "kgs", "kilogram"}
            else "litre"
        )
        add_filter("capacity", capacity.group(1), "eq", canonical_unit)
        requested_fields.append("capacity")

    connectivity_values = []
    for pattern, value in (
        (r"\bgps\b", "GPS"),
        (r"\b(?:cellular|lte|4g|5g|e-?sim)\b", "Cellular"),
        (r"\bwi[ -]?fi\b", "Wi-Fi"),
    ):
        if re.search(pattern, normalized):
            connectivity_values.append(value)
    for value in connectivity_values:
        add_filter("connectivity", value, "contains")
    if connectivity_values:
        requested_fields.append("connectivity")

    if re.search(r"\binverter\b", normalized):
        if category_slug in {"air-conditioners", "refrigerators"}:
            add_filter("compressor", "Inverter", "contains")
            requested_fields.append("compressor")
        elif category_slug == "washing-machines":
            add_filter("motor", "Inverter", "contains")
            requested_fields.append("motor")
        else:
            add_filter("inverter", "Yes", "eq")
            requested_fields.append("inverter")

    use_case = None
    for pattern, value in (
        (r"\b(?:gaming|game|games)\b", "gaming"),
        (r"\b(?:study|student|parhai|padhai|office)\b", "study and office"),
        (r"\b(?:camera|photography|photo|selfie)\b", "photography"),
        (r"\b(?:fitness|workout|running|health)\b", "fitness"),
        (r"\b(?:travel|travelling|safar)\b", "travel"),
    ):
        if re.search(pattern, normalized):
            use_case = value
            break

    return filters, list(dict.fromkeys(requested_fields)), use_case


def validate_attribute_filters(
    filters: object,
    *,
    allowed_attributes: set[str],
) -> list[dict[str, str]]:
    """Keep only typed filters backed by the selected category vocabulary."""

    if not isinstance(filters, list):
        return []
    result = []
    for raw in filters[:20]:
        if not isinstance(raw, dict):
            continue
        attribute = normalize_attribute_name(raw.get("attribute"))
        operator = str(raw.get("operator", "eq")).lower()
        value = " ".join(str(raw.get("value", "")).split())
        if (
            not attribute
            or attribute not in allowed_attributes
            or operator not in {"eq", "contains", "gte", "lte"}
            or not value
        ):
            continue
        item = {
            "attribute": attribute,
            "operator": operator,
            "value": value[:160],
        }
        unit = " ".join(str(raw.get("unit", "")).split())
        if unit:
            item["unit"] = unit[:30]
        if item not in result:
            result.append(item)
    return result


def _derived_aliases(category: Category) -> set[str]:
    aliases = {
        normalize_catalog_text(category.name),
        normalize_catalog_text(category.slug.replace("-", " ")),
    }
    for source in tuple(aliases):
        words = source.split()
        # The final noun makes future multi-word categories discoverable
        # without another alias/code release ("Digital Cameras" -> "camera").
        # If multiple categories share that noun, resolution deliberately
        # returns ambiguous rather than guessing.
        if words:
            aliases.add(words[-1])
            if words[-1].endswith("s") and len(words[-1]) > 3:
                aliases.add(words[-1][:-1])
    aliases.update(
        normalize_catalog_text(alias)
        for alias in KNOWN_CATEGORY_ALIASES.get(category.slug, ())
    )
    return {alias for alias in aliases if alias}


@dataclass(frozen=True)
class AssistantCategoryOption:
    """One leaf category the assistant may resolve at runtime."""

    id: int
    slug: str
    name: str
    aliases: tuple[str, ...]
    attributes: tuple[str, ...]
    available_listing_count: int = 0

    def prompt_value(self) -> dict[str, object]:
        return {
            "slug": self.slug,
            "name": self.name,
            "aliases": list(self.aliases),
            "attributes": list(self.attributes),
            "has_available_offers": self.available_listing_count > 0,
        }


def build_category_options(
    category_rows: Iterable[tuple[Category, int]],
    *,
    stored_attribute_keys: dict[str, set[str]] | None = None,
) -> list[AssistantCategoryOption]:
    """Build model/parser options from live leaf categories and stored data."""

    stored_attribute_keys = stored_attribute_keys or {}
    rows = list(category_rows)
    row_slugs = {category.slug for category, _ in rows}
    options = []
    for category, available_count in rows:
        if category.slug == "smartphones" and "mobile-phones" in row_slugs:
            continue
        profile = PROFILES.get(category.slug)
        attributes = set(COMMON_FILTER_ATTRIBUTES)
        attributes.update(stored_attribute_keys.get(category.slug, set()))
        if profile is not None:
            attributes.update(profile.keys)
        options.append(
            AssistantCategoryOption(
                id=category.id,
                slug=category.slug,
                name=category.name,
                aliases=tuple(sorted(_derived_aliases(category), key=lambda item: (-len(item), item))),
                attributes=tuple(sorted(attributes)),
                available_listing_count=int(available_count or 0),
            )
        )
    return sorted(options, key=lambda option: option.name.lower())


def resolve_category_option(
    value: str,
    options: Iterable[AssistantCategoryOption],
    *,
    scan_message: bool = True,
) -> AssistantCategoryOption | None:
    """Resolve a category hint or message without guessing a weak overlap."""

    normalized = normalize_catalog_text(value)
    if not normalized:
        return None

    exact_candidates = []
    contained_candidates = []
    padded = f" {normalized} "
    for option in options:
        identifiers = {
            normalize_catalog_text(option.slug),
            normalize_catalog_text(option.name),
            *option.aliases,
        }
        if normalized in identifiers:
            exact_candidates.append(option)
            continue
        if scan_message:
            matched_length = max(
                (
                    len(alias)
                    for alias in identifiers
                    if alias and f" {alias} " in padded
                ),
                default=0,
            )
            if matched_length:
                contained_candidates.append((matched_length, option))

    if len(exact_candidates) == 1:
        return exact_candidates[0]
    if contained_candidates:
        contained_candidates.sort(key=lambda item: (-item[0], item[1].name))
        best_length = contained_candidates[0][0]
        best = [option for length, option in contained_candidates if length == best_length]
        if len(best) == 1:
            return best[0]
    return None


def allowed_attributes_for(
    category_slug: str | None,
    options: Iterable[AssistantCategoryOption],
) -> set[str]:
    for option in options:
        if option.slug == category_slug:
            return {
                normalize_attribute_name(attribute)
                for attribute in option.attributes
            }
    return {
        normalize_attribute_name(attribute)
        for attribute in COMMON_FILTER_ATTRIBUTES
    }


__all__ = [
    "AssistantCategoryOption",
    "COMMON_FILTER_ATTRIBUTES",
    "KNOWN_CATEGORY_ALIASES",
    "allowed_attributes_for",
    "build_category_options",
    "extract_local_attribute_filters",
    "normalize_catalog_text",
    "normalize_attribute_name",
    "resolve_category_option",
    "validate_attribute_filters",
]
