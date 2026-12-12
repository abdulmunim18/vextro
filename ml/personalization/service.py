"""One personalization service for behaviour, ratings, and cold start.

Shopping actions (views, comparisons, store clicks, saved products, alerts,
searches) are ranked by ``personalization.behaviour``. Without actions the
ranker is the cold-start service: content TF-IDF, item-based ratings, the
tuned hybrid, stated context, popularity, and product eligibility. Its alpha
is 1 and the normalization is rating_scale because that pair won the
validation comparison. It is not a default of one half.

The saved luxury-beauty collaborative model is loaded only when the caller
asks for it and at least one product id overlaps that model. It is never
applied to the VEXTRO catalog, whose ids do not overlap those Amazon ids.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from personalization import behaviour
from personalization.cold_start import (
    MODEL_VERSION,
    ColdStartService,
    ShoppingContext,
    _context,
    _matches,
    _within_budget,
)
from personalization.collaborative import (
    NEIGHBORS,
    ItemNeighborhood,
    _eligible_ids,
    load_collaborative_model,
)
from personalization.content import ContentIndex
from personalization.prepare import PersonalizationDataError
from shared.model_cache import cached, file_stamp

TUNED_ALPHA = 1.0
TUNED_NORMALIZATION = "rating_scale"
NOT_ENOUGH_ACTIVITY = (
    "There is not enough activity yet, so this list is not personalised. "
    "View, save or search for products to get suggestions of your own."
)
SAVED_COLLABORATIVE_DIRECTORY = Path(__file__).resolve().parents[1] / "artifacts" / "personalization"
CATALOG_COLUMNS = (
    "product_id",
    "product_name",
    "brand",
    "category",
    "description",
    "specifications",
    "price",
    "is_active",
    "is_available",
)
INTERACTION_TYPES = frozenset(
    {"view", "compare", "click", "review", "wishlist", "cart", "purchase", "verified_purchase"}
)
_CONTENT_CACHE: dict[str, ContentIndex] = {}


class RecommendationService:
    """Fit the supplied catalog and return the five-field recommendation response."""

    def recommend(
        self,
        user_id: object,
        products: pd.DataFrame | Sequence[Mapping[str, object]],
        interactions: pd.DataFrame | Sequence[Mapping[str, object]] | None = None,
        *,
        categories: Sequence[str] | None = None,
        brands: Sequence[str] | None = None,
        budget_min: float | None = None,
        budget_max: float | None = None,
        search_terms: Sequence[str] | None = None,
        limit: int = 5,
        collaborative_model: str = "fit_interactions",
        search_history: Sequence[Mapping[str, object]] | None = None,
        include_strategy: bool = False,
        now: datetime | None = None,
    ) -> dict[str, object]:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 20:
            raise PersonalizationDataError("limit must be from 1 to 20.")
        if (
            budget_min is not None
            and budget_max is not None
            and float(budget_min) > float(budget_max)
        ):
            raise PersonalizationDataError("budget_min cannot be greater than budget_max.")
        frame, identifiers = prepare_catalog(products)
        if frame.empty or not _eligible_ids(frame):
            return _payload(
                _require_known_user(user_id),
                [],
                [],
                "No eligible product is in the catalog.",
            )
        records = [] if interactions is None else _as_records(interactions)
        ratings, history = prepare_interactions(records)  # validates every record
        model = load_item_model(set(frame["product_id"]), ratings, collaborative_model)
        try:
            content = _cached_content(frame)
        except PersonalizationDataError as error:
            if str(error) == "No product has text that can be vectorized.":
                return _payload(
                    _require_known_user(user_id),
                    [],
                    [],
                    "No product has text that can be compared.",
                )
            raise
        service = ColdStartService(
            content,
            model,
            frame,
            alpha=TUNED_ALPHA,
            normalization=TUNED_NORMALIZATION,
        )
        context = _context(
            list(categories or []),
            list(brands or []),
            budget_min,
            budget_max,
            list(search_terms or []),
        )
        if any(_is_action(record) for record in records) or search_history:
            return _from_behaviour(
                _require_known_user(user_id),
                records,
                search_history or [],
                frame=frame,
                identifiers=identifiers,
                content=content,
                cold_start=service,
                context=context,
                limit=limit,
                include_strategy=include_strategy,
                now=now or datetime.now(timezone.utc),
            )
        ranked = service.recommend(
            user_id,
            history,
            categories=list(categories or []),
            brands=list(brands or []),
            budget_min=budget_min,
            budget_max=budget_max,
            search_terms=list(search_terms or []),
            limit=limit,
        )
        product_ids = [identifiers.get(str(product_id), str(product_id)) for product_id in ranked["product_ids"]]
        scores = [float(score) for score in ranked["scores"]]
        reason = str(ranked["reason"])
        strategy = _strategy(str(ranked.get("strategy", "")), scores)
        if include_strategy and strategy == "catalog" and product_ids:
            # A signed-in shopper acts on products rather than rating them.
            reason = NOT_ENOUGH_ACTIVITY
        payload = _payload(ranked["user_id"], product_ids, scores, reason)
        if include_strategy:
            payload["strategy"] = strategy
        return payload


def recommend_from_records(
    user_id: object,
    products: pd.DataFrame | Sequence[Mapping[str, object]],
    interactions: pd.DataFrame | Sequence[Mapping[str, object]] | None = None,
    *,
    categories: Sequence[str] | None = None,
    brands: Sequence[str] | None = None,
    budget_min: float | None = None,
    budget_max: float | None = None,
    search_terms: Sequence[str] | None = None,
    limit: int = 5,
    collaborative_model: str = "fit_interactions",
    search_history: Sequence[Mapping[str, object]] | None = None,
    include_strategy: bool = False,
    now: datetime | None = None,
) -> dict[str, object]:
    """Rank products for one user. `user_id` is returned unchanged."""

    return RecommendationService().recommend(
        user_id,
        products,
        interactions,
        categories=categories,
        brands=brands,
        budget_min=budget_min,
        budget_max=budget_max,
        search_terms=search_terms,
        limit=limit,
        collaborative_model=collaborative_model,
        search_history=search_history,
        include_strategy=include_strategy,
        now=now,
    )


def _is_action(record: Mapping[str, object]) -> bool:
    """A shopping action without a star rating (a view, a click, a save...)."""

    rating = record.get("rating")
    unrated = rating is None or (isinstance(rating, float) and math.isnan(rating))
    return unrated and record.get("interaction_type") in behaviour.BEHAVIOUR_TYPES


def _strategy(name: str, scores: Sequence[float]) -> str:
    """Tell the caller whether a list is personalised."""

    if name == "hybrid":
        return "ratings"
    if name == "context":
        return "context"
    return "popular" if any(scores) else "catalog"  # no ratings: catalog order


def _from_behaviour(
    user: object,
    records: Sequence[Mapping[str, object]],
    search_history: Sequence[Mapping[str, object]],
    *,
    frame: pd.DataFrame,
    identifiers: Mapping[str, object],
    content: ContentIndex,
    cold_start: ColdStartService,
    context: ShoppingContext,
    limit: int,
    include_strategy: bool,
    now: datetime,
) -> dict[str, object]:
    """Rank from the shopper's actions; say so when there are none of theirs."""

    settings = behaviour.load_settings()
    strengths = behaviour.decayed_strengths(records, now=now, half_life_days=settings["half_life_days"])
    ranker = behaviour.BehaviourRanker(
        content, strengths, alpha=settings["alpha"], shrinkage=settings["shrinkage"]
    )
    eligible = _eligible_ids(frame)
    allowed = {
        str(row["product_id"])
        for row in frame.to_dict("records")
        if str(row["product_id"]) in eligible
        and (not context.categories or _matches(row.get("category"), context.categories))
        and (not context.brands or _matches(row.get("brand"), context.brands))
        and _within_budget(row.get("price"), context)
    }
    names = dict(zip(frame["product_id"].astype(str), frame["product_name"]))
    seen = ranker.seen(user)
    items = ranker.user_items(user)
    past = []
    for search in search_history:
        recency = behaviour.decay(search.get("timestamp"), now, settings["half_life_days"])
        if recency is not None:
            past.append((str(search.get("query") or ""), behaviour.SEARCH_WEIGHT * recency))

    def answer(ranked: list[tuple[str, float]], reason: str, strategy: str) -> dict[str, object]:
        payload = _payload(
            user,
            [identifiers.get(product_id, product_id) for product_id, _score in ranked],
            [round(score, 6) for _product_id, score in ranked],
            reason,
        )
        payload["model_version"] = behaviour.MODEL_VERSION
        if include_strategy:
            payload["strategy"] = strategy
        return payload

    queries = ranker.query_vectors(past)
    if items or queries:
        stated = [(term, behaviour.STATED_SEARCH_WEIGHT) for term in context.search_terms]
        queries = queries + ranker.query_vectors(stated)
        ranked = ranker.rank(
            ranker.scores(items, queries),
            allowed=allowed,
            exclude=seen,
            limit=limit,
            new_places=behaviour.new_product_places(limit, settings["new_product_share"]),
        )
        if ranked:
            return answer(ranked, ranker.explain(ranked[0][0], items, queries, names), "behaviour")
    if context.any():
        rows, reason = cold_start._from_context(context, seen, limit)
        return answer([(row["product_id"], float(row["score"])) for row in rows], reason, "context")
    popularity = dict(zip(ranker.ids, ranker.popularity))
    popular = sorted(
        (product_id for product_id in allowed - seen if popularity.get(product_id, 0.0) > 0),
        key=lambda product_id: (-popularity[product_id], str(product_id)),
    )[:limit]
    if popular:
        return answer(
            [(product_id, float(popularity[product_id])) for product_id in popular],
            "Popular with other shoppers. This list is not personalised yet: "
            "view, save or search for products to get suggestions of your own.",
            "popular",
        )
    rest = sorted(allowed - seen, key=lambda product_id: (len(product_id), product_id))[:limit]
    return answer([(product_id, 0.0) for product_id in rest], NOT_ENOUGH_ACTIVITY, "catalog")


def prepare_catalog(
    products: pd.DataFrame | Sequence[Mapping[str, object]],
) -> tuple[pd.DataFrame, dict[str, object]]:
    """Turn product records into the columns the content index already uses.

    Integer ids are kept in the returned map so the response can restore them.
    The frame itself uses the string form, which is what the index stores.
    """

    records = _as_records(products)
    identifiers: dict[str, object] = {}
    rows: list[dict[str, object]] = []
    for record in records:
        original = _original_id(record.get("product_id"))
        key = str(original).strip()
        if not key:
            raise PersonalizationDataError("product_id is required.")
        if key in identifiers:
            raise PersonalizationDataError("Each product_id must appear once.")
        name = record.get("product_name", record.get("name"))
        if name is None or not str(name).strip():
            raise PersonalizationDataError("product_name is required.")
        identifiers[key] = original
        rows.append(
            {
                "product_id": key,
                "product_name": str(name).strip(),
                "brand": _text_or_none(record.get("brand")),
                "category": _text_or_none(record.get("category")),
                "description": _text_or_none(record.get("description")),
                "specifications": flatten_specifications(record.get("specifications")),
                "price": _price(record.get("price")),
                "is_active": _flag(record.get("is_active")),
                "is_available": _flag(record.get("is_available")),
            }
        )
    frame = pd.DataFrame(rows, columns=list(CATALOG_COLUMNS))
    return frame, identifiers


def prepare_interactions(
    interactions: pd.DataFrame | Sequence[Mapping[str, object]] | None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split supplied events into a rating matrix and a rating history.

    Only star ratings enter this matrix. Actions without a rating are ranked by
    ``personalization.behaviour``; they are never treated as reviews. The
    history keeps the rated rows for the cold-start profile. Duplicate
    user-product ratings keep the last value so two stars are not added.
    """

    records = [] if interactions is None else _as_records(interactions)
    rated: list[dict[str, object]] = []
    for record in records:
        user = _original_id(record.get("user_id"), label="user_id")
        product = _original_id(record.get("product_id"), label="product_id")
        interaction_type = record.get("interaction_type") or "review"
        if interaction_type not in INTERACTION_TYPES:
            raise PersonalizationDataError(
                "interaction_type must be a view, compare, click, review, wishlist, cart, or purchase."
            )
        rating = record.get("rating")
        if rating is None or (isinstance(rating, float) and math.isnan(rating)):
            continue
        stars = _stars(rating)
        rated.append(
            {
                "user_id": str(user),
                "product_id": str(product).strip(),
                "rating": stars,
                "interaction_type": "review",
            }
        )
    columns = ["user_id", "product_id", "rating", "interaction_type"]
    if not rated:
        empty = pd.DataFrame(columns=columns)
        return empty, empty
    frame = pd.DataFrame(rated, columns=columns)
    frame = frame.drop_duplicates(["user_id", "product_id"], keep="last").reset_index(drop=True)
    return frame, frame


def flatten_specifications(value: object) -> str | None:
    """Turn a specification object into the text the product document uses."""

    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    if isinstance(value, str):
        return _text_or_none(value)
    if isinstance(value, dict):
        parts = [_specification_pair(key, item) for key, item in value.items()]
        text = " ".join(part for part in parts if part)
        return text or None
    if isinstance(value, (list, tuple)):
        parts = [flatten_specifications(item) for item in value]
        text = " ".join(part for part in parts if part)
        return text or None
    return _text_or_none(value)


def load_item_model(
    catalog_ids: set[str],
    ratings: pd.DataFrame,
    source: str,
) -> ItemNeighborhood:
    """Load the item model for this catalog.

    `fit_interactions` fits the supplied stars, or an empty model when there
    are none. An empty model makes the popularity path say that nobody has
    rated a product, instead of raising. `saved_beauty` loads the trained
    luxury-beauty model only when a product id overlaps it.
    """

    if source == "saved_beauty":
        saved_ids = saved_collaborative_product_ids()
        if catalog_ids.isdisjoint(saved_ids):
            raise PersonalizationDataError(
                "The saved collaborative model has no product ids in common with this catalog, "
                "so it is not applied."
            )
        model = _saved_item_model()
        if not isinstance(model, ItemNeighborhood):
            raise PersonalizationDataError(
                "The saved collaborative model is not the item-based model this service uses."
            )
        return model
    if source != "fit_interactions":
        raise PersonalizationDataError(
            "The collaborative model must be fit_interactions or saved_beauty."
        )
    if ratings.empty:
        return empty_item_model()
    neighbor_count = min(NEIGHBORS, max(1, int(ratings["product_id"].nunique()) - 1))
    return ItemNeighborhood(neighbors=neighbor_count).fit(ratings)


def saved_collaborative_product_ids() -> set[str]:
    """Read the product ids stored with the trained collaborative model."""

    path = SAVED_COLLABORATIVE_DIRECTORY / "collaborative_products.csv"
    if not path.is_file():
        raise PersonalizationDataError("The saved collaborative model is not available in this workspace.")
    return set(pd.read_csv(path)["product_id"].astype(str))


def _saved_item_model() -> ItemNeighborhood:
    """Load the trained item model once for this process."""

    directory = SAVED_COLLABORATIVE_DIRECTORY
    names = (
        "collaborative_model.json",
        "collaborative_model.npz",
        "collaborative_users.csv",
        "collaborative_products.csv",
    )
    stamps = tuple(file_stamp(directory / name) for name in names)
    if any(stamp is None for stamp in stamps):
        loaded = load_collaborative_model(directory)
    else:
        loaded = cached(("collaborative", stamps), lambda: load_collaborative_model(directory))
    if not isinstance(loaded, ItemNeighborhood):
        raise PersonalizationDataError(
            "The saved collaborative model is not the item-based model this service uses."
        )
    return loaded


def empty_item_model() -> ItemNeighborhood:
    """An item model with no users and no products."""

    model = ItemNeighborhood(neighbors=1)
    model.users = []
    model.items = []
    model.user_index = {}
    model.item_index = {}
    model.global_mean = 0.0
    model.user_means = np.zeros(0)
    model.item_means = np.zeros(0)
    model.item_counts = np.zeros(0)
    model._raw = None
    model._inverse = []
    return model


def _payload(
    user_id: object,
    product_ids: list[object],
    scores: list[float],
    reason: str,
) -> dict[str, object]:
    if not reason.strip():
        raise PersonalizationDataError("A recommendation needs a reason.")
    return {
        "user_id": user_id,
        "product_ids": product_ids,
        "scores": scores,
        "reason": reason,
        "model_version": MODEL_VERSION,
    }


def _cached_content(frame: pd.DataFrame) -> ContentIndex:
    token = hashlib.sha256(
        frame.to_json(orient="records").encode("utf-8")
    ).hexdigest()
    cached = _CONTENT_CACHE.get(token)
    if cached is not None:
        return cached
    index = ContentIndex(frame)
    index.fit(build_neighbors=False)
    if len(_CONTENT_CACHE) >= 4:
        _CONTENT_CACHE.pop(next(iter(_CONTENT_CACHE)))
    _CONTENT_CACHE[token] = index
    return index


def _as_records(
    values: pd.DataFrame | Sequence[Mapping[str, object]],
) -> list[Mapping[str, object]]:
    if isinstance(values, pd.DataFrame):
        return values.to_dict("records")
    return list(values)


def _original_id(value: object, *, label: str = "product_id") -> object:
    if isinstance(value, bool) or value is None:
        raise PersonalizationDataError(f"{label} is required.")
    if isinstance(value, int):
        return value
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, float) and math.isfinite(value) and value.is_integer():
        return int(value)
    if isinstance(value, np.floating) and math.isfinite(float(value)) and float(value).is_integer():
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise PersonalizationDataError(f"{label} is required.")
        return text
    raise PersonalizationDataError(f"{label} is required.")


def _require_known_user(user_id: object) -> object:
    if user_id is None or isinstance(user_id, bool):
        raise PersonalizationDataError("user_id is required.")
    if isinstance(user_id, str) and not user_id.strip():
        raise PersonalizationDataError("user_id is required.")
    if isinstance(user_id, str) or isinstance(user_id, int):
        return user_id.strip() if isinstance(user_id, str) else user_id
    raise PersonalizationDataError("user_id is required.")


def _flag(value: object) -> bool:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return True
    return bool(value)


def _text_or_none(value: object) -> str | None:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    text = str(value).strip()
    return text or None


def _price(value: object) -> float | None:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    if isinstance(value, str) and not value.strip():
        return None
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise PersonalizationDataError("A product price must be a number.") from error
    if not math.isfinite(number):
        raise PersonalizationDataError("A product price must be a number.")
    return number


def _stars(value: object) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise PersonalizationDataError("A rating must be a whole number from 1 to 5.") from error
    if not math.isfinite(number) or abs(number - round(number)) > 1e-6:
        raise PersonalizationDataError("A rating must be a whole number from 1 to 5.")
    stars = int(round(number))
    if stars < 1 or stars > 5:
        raise PersonalizationDataError("A rating must be a whole number from 1 to 5.")
    return float(stars)


def _specification_pair(key: object, value: object) -> str:
    label = "" if key is None else str(key).strip()
    rendered = flatten_specifications(value)
    return " ".join(part for part in (label, rendered) if part)
