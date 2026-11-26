"""Cold-start recommendations for a user or a product with no history.

VEXTRO's user table stores an account: name, email, password, active flag,
and roles. It does not store age, gender, location, or other demographic
attributes. This service does not read those fields and does not infer them.

Shopping context is used only when the caller supplies it in the request.
The database has no selected-category, budget, brand-preference, or search-log
table. Notification preferences are email and push settings, not product taste.

A new product is ranked from its text: name, description, category, brand,
and specifications. A user with no useful ratings and no supplied context
receives eligible products ordered by how many people rated them.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from personalization.collaborative import CollaborativeModel, _eligible_ids, _lookup
from personalization.content import ContentIndex, clean_product_text
from personalization.hybrid import HybridRecommender, as_reviews
from personalization.prepare import PersonalizationDataError

MODEL_VERSION = "hybrid_v1"


@dataclass(frozen=True)
class ShoppingContext:
    """Preferences the user stated for this request. All fields are optional."""

    categories: tuple[str, ...] = ()
    brands: tuple[str, ...] = ()
    budget_min: float | None = None
    budget_max: float | None = None
    search_terms: tuple[str, ...] = ()

    def any(self) -> bool:
        return bool(self.categories or self.brands or self.search_terms or self.has_budget())

    def has_budget(self) -> bool:
        return self.budget_min is not None or self.budget_max is not None


class ColdStartService:
    """Choose hybrid, stated-preference, or popularity recommendations."""

    def __init__(
        self,
        content: ContentIndex,
        collaborative: CollaborativeModel,
        products: pd.DataFrame,
        *,
        alpha: float = 1.0,
        normalization: str = "rating_scale",
    ) -> None:
        self.content = content
        self.collaborative = collaborative
        self.products = products.reset_index(drop=True)
        self.hybrid = HybridRecommender(
            content,
            collaborative,
            alpha=alpha,
            normalization=normalization,
        )
        self._names = self.products.set_index("product_id") if not self.products.empty else pd.DataFrame()
        self._eligible = _eligible_ids(self.products)

    def recommend(
        self,
        user_id: object,
        history: pd.DataFrame | None = None,
        *,
        categories: list[str] | None = None,
        brands: list[str] | None = None,
        budget_min: float | None = None,
        budget_max: float | None = None,
        search_terms: list[str] | None = None,
        limit: int = 5,
    ) -> dict[str, object]:
        user = _require_user(user_id)
        context = _context(categories, brands, budget_min, budget_max, search_terms)
        context = self._drop_empty_search(context)
        interactions = _interactions(history)
        if self._useful_history(str(user) if not isinstance(user, str) else user, interactions):
            ranked = self.hybrid.recommend(str(user), self.products, interactions, limit=limit)
            reason = _first_reason(
                ranked["recommendations"],
                "No eligible product matched the products you rated.",
            )
            return _response(user, ranked["recommendations"], reason, "hybrid")
        if context.any():
            rows, reason = self._from_context(context, _seen_ids(interactions, user), limit)
            return _response(user, rows, reason, "context")
        rows, reason = self._popular( _seen_ids(interactions, user), limit)
        return _response(user, rows, reason, "popularity")

    def similar_products(self, product_id: object, *, limit: int = 5) -> dict[str, object]:
        """Content neighbors for a catalog product, including one with no ratings."""

        identifier = "" if product_id is None else str(product_id).strip()
        if not identifier or identifier not in set(self.products["product_id"].astype(str)):
            return _response(
                None,
                [],
                "This product is not in the catalog.",
                "missing_product",
            )
        if identifier not in self._eligible:
            return _response(
                None,
                [],
                "This product is not eligible.",
                "ineligible_product",
            )
        scores = self.content.score_indexed_product(identifier)
        if scores is None:
            return _response(
                None,
                [],
                "This product has no text that can be compared.",
                "new_product",
            )
        name = _lookup(self._names, identifier, "product_name")
        fields = []
        if _present(name):
            fields.append("name")
        if _present(_lookup(self._names, identifier, "description")):
            fields.append("description")
        if _present(_lookup(self._names, identifier, "brand")):
            fields.append("brand")
        if _present(_lookup(self._names, identifier, "specifications")):
            fields.append("specifications")
        if self.content.category_in_documents and _present(_lookup(self._names, identifier, "category")):
            fields.append("category")
        if not fields:
            fields = ["name"]
        order = np.argsort(np.where(np.isfinite(scores), scores, -np.inf))[::-1]
        rows = []
        ids = self.content.indexed_product_ids()
        cold = identifier not in self.collaborative.item_index
        for position in order:
            if not np.isfinite(scores[int(position)]) or float(scores[int(position)]) <= 0:
                continue
            neighbor = ids[int(position)]
            if neighbor == identifier or neighbor not in self._eligible:
                continue
            rows.append(
                {
                    "product_id": neighbor,
                    "score": round(float(scores[int(position)]), 6),
                }
            )
            if len(rows) >= limit:
                break
        reason = f"Similar to {name} based on its {_english_join(fields)}."
        if cold:
            reason = f"{name} has no ratings. " + reason
        return _response(None, rows, reason, "new_product")

    def _drop_empty_search(self, context: ShoppingContext) -> ShoppingContext:
        """A search made only of stop words is not a stated preference."""

        if not context.search_terms or self.content.vectorizer is None:
            return context
        analyzer = self.content.vectorizer.build_analyzer()
        tokens = analyzer(clean_product_text(" ".join(context.search_terms)))
        if tokens:
            return context
        return ShoppingContext(
            categories=context.categories,
            brands=context.brands,
            budget_min=context.budget_min,
            budget_max=context.budget_max,
            search_terms=(),
        )

    def _useful_history(self, user_id: str, interactions: pd.DataFrame) -> bool:
        if interactions.empty or user_id not in set(interactions["user_id"].astype(str)):
            return False
        scored = self.content.score_user(user_id, interactions)
        if scored["profile_status"] == "ready":
            return True
        return self.hybrid.alpha < 1 and user_id in self.collaborative.user_index

    def _from_context(
        self,
        context: ShoppingContext,
        seen: set[str],
        limit: int,
    ) -> tuple[list[dict[str, object]], str]:
        search_scores = None
        if context.search_terms:
            search_scores = self.content.score_text(" ".join(context.search_terms))
        search_index = {
            product_id: index
            for index, product_id in enumerate(self.content.indexed_product_ids())
        }
        ranked: list[tuple[float, int, float, str, dict[str, object]]] = []
        for record in self.products.to_dict("records"):
            product_id = str(record["product_id"])
            if product_id in seen or product_id not in self._eligible:
                continue
            if not _within_budget(record.get("price"), context):
                continue
            category_match = _matches(record.get("category"), context.categories)
            brand_match = _matches(record.get("brand"), context.brands)
            if context.categories and not category_match:
                continue
            if context.brands and not brand_match:
                continue
            search_score = 0.0
            if search_scores is not None:
                position = search_index.get(product_id)
                if position is not None and np.isfinite(search_scores[position]):
                    search_score = max(0.0, float(search_scores[position]))
            if context.search_terms and not context.categories and not context.brands and search_score <= 0:
                continue
            score = float(category_match) + float(brand_match) + search_score
            if context.categories or context.brands or context.search_terms:
                if score <= 0 and not context.has_budget():
                    continue
            count, mean = self._support(product_id)
            ranked.append((score, count, mean, product_id, record))
        if not ranked:
            return [], _empty_context_reason(context)
        # A budget by itself is a popularity ranking inside the price range.
        # A stated category, brand, or search keeps an unrated product that matches.
        if context.has_budget() and not context.categories and not context.brands and not context.search_terms:
            rated = [item for item in ranked if item[1] > 0]
            if rated:
                ranked = rated
        ranked.sort(key=lambda item: (-item[0], -item[1], -item[2], _catalog_id_key(item[3])))
        rows = []
        for score, count, _mean, product_id, _record in ranked[:limit]:
            shown = score if score > 0 else float(count)
            rows.append({"product_id": product_id, "score": round(shown, 6)})
        return rows, _context_reason(context)

    def _popular(self, seen: set[str], limit: int) -> tuple[list[dict[str, object]], str]:
        """Eligible products with the most ratings, then the higher average, then id."""

        ranked: list[tuple[int, float, str]] = []
        for product_id in self._eligible:
            if product_id in seen:
                continue
            count, mean = self._support(product_id)
            if count <= 0:
                continue
            ranked.append((count, mean, product_id))
        ranked.sort(key=lambda item: (-item[0], -item[1], _catalog_id_key(item[2])))
        if not ranked:
            leftovers = sorted(
                (product_id for product_id in self._eligible if product_id not in seen),
                key=_catalog_id_key,
            )
            rows = [{"product_id": product_id, "score": 0.0} for product_id in leftovers[:limit]]
            return rows, "No product has been rated, so this list follows catalog order."
        rows = [
            {"product_id": product_id, "score": float(count)}
            for count, _mean, product_id in ranked[:limit]
        ]
        return rows, (
            "Recommended because these are the eligible products the most people rated, "
            "with the higher average rating first when the counts tie."
        )

    def _support(self, product_id: str) -> tuple[int, float]:
        position = self.collaborative.item_index.get(product_id)
        if position is None:
            return 0, 0.0
        return int(self.collaborative.item_counts[position]), float(self.collaborative.item_means[position])


def _catalog_id_key(product_id: str) -> tuple[int, int | str]:
    """Sort all-digit ids numerically. Other ids stay in lexicographic order."""

    if product_id.isdigit():
        return (0, int(product_id))
    return (1, product_id)


def _response(
    user_id: object,
    rows: list[dict[str, object]],
    reason: str,
    strategy: str,
) -> dict[str, object]:
    return {
        "user_id": user_id,
        "product_ids": [row["product_id"] for row in rows],
        "scores": [row["score"] for row in rows],
        "reason": reason,
        "model_version": MODEL_VERSION,
        "strategy": strategy,
    }


def _require_user(user_id: object) -> object:
    if user_id is None:
        raise PersonalizationDataError("user_id is required.")
    if isinstance(user_id, str):
        cleaned = user_id.strip()
        if not cleaned:
            raise PersonalizationDataError("user_id is required.")
        return cleaned
    if isinstance(user_id, bool) or not isinstance(user_id, int):
        raise PersonalizationDataError("user_id is required.")
    return user_id


def _context(
    categories: list[str] | None,
    brands: list[str] | None,
    budget_min: float | None,
    budget_max: float | None,
    search_terms: list[str] | None,
) -> ShoppingContext:
    return ShoppingContext(
        categories=_labels(categories),
        brands=_labels(brands),
        budget_min=_bound(budget_min),
        budget_max=_bound(budget_max),
        search_terms=_labels(search_terms),
    )


def _labels(values: list[str] | None) -> tuple[str, ...]:
    if not values:
        return ()
    cleaned = []
    for value in values:
        text = "" if value is None else str(value).strip()
        if text:
            cleaned.append(text)
    return tuple(cleaned)


def _bound(value: float | None) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise PersonalizationDataError("A budget bound must be a number.") from error
    if not np.isfinite(number) or number < 0:
        raise PersonalizationDataError("A budget bound must be zero or greater.")
    return number


def _interactions(history: pd.DataFrame | None) -> pd.DataFrame:
    if history is None or history.empty:
        return pd.DataFrame(columns=["user_id", "product_id", "interaction_type", "rating"])
    frame = history.copy()
    if "interaction_type" not in frame.columns:
        frame["interaction_type"] = "review"
    return frame


def _seen_ids(history: pd.DataFrame, user_id: object) -> set[str]:
    if history.empty or "user_id" not in history.columns:
        return set()
    rows = history.loc[history["user_id"].astype(str).eq(str(user_id)), "product_id"]
    return {str(product_id) for product_id in rows if str(product_id).strip()}


def _within_budget(price: object, context: ShoppingContext) -> bool:
    if not context.has_budget():
        return True
    if price is None or (isinstance(price, float) and np.isnan(price)):
        return False
    try:
        amount = float(price)
    except (TypeError, ValueError):
        return False
    if not np.isfinite(amount):
        return False
    if context.budget_min is not None and amount < context.budget_min:
        return False
    if context.budget_max is not None and amount > context.budget_max:
        return False
    return True


def _matches(value: object, wanted: tuple[str, ...]) -> bool:
    if not wanted:
        return False
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return False
    text = str(value).strip().casefold()
    return text in {item.casefold() for item in wanted}


def _context_reason(context: ShoppingContext) -> str:
    parts = []
    if context.categories:
        parts.append("your selected " + _join("category", context.categories))
    if context.brands:
        parts.append("your selected " + _join("brand", context.brands))
    if context.search_terms:
        parts.append("your search for " + ", ".join(context.search_terms))
    if context.has_budget():
        parts.append("your budget of " + _budget_text(context))
    if not parts:
        return "No stated preference matched an eligible product."
    return "Based on " + " and ".join(parts) + "."


def _empty_context_reason(context: ShoppingContext) -> str:
    if context.has_budget() and not context.categories and not context.brands and not context.search_terms:
        return "No eligible product has a price inside " + _budget_text(context) + "."
    if context.categories and not context.brands and not context.search_terms and not context.has_budget():
        return "No eligible product is in " + _join("category", context.categories) + "."
    return "No eligible product matched the preferences you supplied."


def _budget_text(context: ShoppingContext) -> str:
    if context.budget_min is not None and context.budget_max is not None:
        return f"{_number(context.budget_min)} to {_number(context.budget_max)}"
    if context.budget_max is not None:
        return f"up to {_number(context.budget_max)}"
    return f"at least {_number(context.budget_min)}"


def _join(label: str, values: tuple[str, ...]) -> str:
    noun = label if len(values) == 1 else label + "s"
    return noun + " " + ", ".join(values)


def _number(value: float | None) -> str:
    if value is None:
        return ""
    if float(value).is_integer():
        return str(int(value))
    return str(value)


def _english_join(items: list[str]) -> str:
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + ", and " + items[-1]


def _present(value: object) -> bool:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return False
    return bool(str(value).strip())


def _first_reason(rows: list[dict[str, object]], fallback: str) -> str:
    if not rows:
        return fallback
    reason = rows[0].get("reason")
    if isinstance(reason, str) and reason.strip():
        return reason
    return fallback
