"""Weighted hybrid of the content model and the item-based rating model.

The two saved models do not share a catalog. The cell-phone TF-IDF index
cannot be added to luxury-beauty rating scores. This module fits the same
content method on the beauty catalog the collaborative model was trained on,
then blends the two scores for each product.

A missing model score contributes 0 to the weighted sum. That 0 means the
model has no score. It is not a stored rating of zero.

Alpha is configurable. The training script chooses it on the validation
split. 0.5 is only the constructor default before that choice.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

import numpy as np
import pandas as pd

from personalization.collaborative import (
    CollaborativeModel,
    ItemNeighborhood,
    _eligible_ids,
    _item_support,
    _lookup,
)
from personalization.content import ContentIndex
from personalization.prepare import PersonalizationDataError

ALPHAS: tuple[float, ...] = tuple(index / 10 for index in range(11))
NORMALIZATIONS: tuple[str, ...] = ("rating_scale", "user_minmax", "user_rank")
SELECTION_TOLERANCE = 0.01
HIT_LIMIT = 5


class HybridRecommender:
    """Rank eligible products by a weighted content and collaborative score."""

    def __init__(
        self,
        content: ContentIndex,
        collaborative: CollaborativeModel,
        *,
        alpha: float = 0.5,
        normalization: str = "rating_scale",
    ) -> None:
        self.content = content
        self.collaborative = collaborative
        self.alpha = _alpha(alpha)
        self.normalization = _normalization(normalization)
        self._catalog_token: int | None = None
        self._eligible: set[str] = set()
        self._names = pd.DataFrame()
        self._universe: tuple[str, ...] = ()
        self._content_position = np.zeros(0, dtype=int)
        self._collaborative_position = np.zeros(0, dtype=int)

    def recommend(
        self,
        user_id: str,
        products: pd.DataFrame,
        history: pd.DataFrame,
        *,
        limit: int = 5,
    ) -> dict[str, object]:
        user = str(user_id).strip()
        if not user:
            raise PersonalizationDataError("user_id is required.")
        self._bind(products)
        interactions = as_reviews(history)
        seen = _seen(interactions, user)
        if not seen:
            return {
                "user_id": user,
                "profile_status": "no_interactions",
                "recommendations": [],
                "cold_start": True,
                "alpha": self.alpha,
                "normalization": self.normalization,
            }
        channels = self._channels(user, interactions, seen)
        content_values = np.asarray(channels["content"], dtype=float)
        collaborative_values = np.asarray(channels["collaborative"], dtype=float)
        evidence = np.asarray(channels["evidence"], dtype=float)
        counts = np.asarray(channels["counts"], dtype=float)
        content_norm, collaborative_norm = normalize_scores(
            content_values,
            collaborative_values,
            self.normalization,
        )
        hybrid = combine_scores(content_norm, collaborative_norm, self.alpha)
        ranking = np.where(np.isfinite(hybrid), hybrid, -np.inf)
        id_rank = _id_rank(self._universe)
        order = np.lexsort((id_rank, -counts, -evidence, -ranking))
        recommendations = []
        used: set[str] = set()
        for position in order:
            if not np.isfinite(hybrid[int(position)]):
                continue
            product_id = self._universe[int(position)]
            if product_id in used or product_id in seen or product_id not in self._eligible:
                continue
            used.add(product_id)
            content_part = self.alpha * (
                0.0 if not np.isfinite(content_norm[int(position)]) else float(content_norm[int(position)])
            )
            collaborative_part = (1.0 - self.alpha) * (
                0.0
                if not np.isfinite(collaborative_norm[int(position)])
                else float(collaborative_norm[int(position)])
            )
            recommendations.append(
                {
                    "product_id": product_id,
                    "product_name": _lookup(self._names, product_id, "product_name"),
                    "brand": _lookup(self._names, product_id, "brand"),
                    "score": round(float(hybrid[int(position)]), 6),
                    "content_score": _round_or_none(channels["content"][int(position)]),
                    "collaborative_score": _round_or_none(channels["collaborative"][int(position)]),
                    "content_weight": round(content_part, 6),
                    "collaborative_weight": round(collaborative_part, 6),
                    "reason": _reason(
                        self,
                        product_id,
                        channels["liked"],
                        seen,
                        content_part,
                        collaborative_part,
                    ),
                }
            )
            if len(recommendations) >= limit:
                break
        status = "ready" if recommendations else "no_eligible_products"
        cold = user not in self.collaborative.user_index and not channels["liked"]
        return {
            "user_id": user,
            "profile_status": status,
            "recommendations": recommendations,
            "cold_start": cold,
            "alpha": self.alpha,
            "normalization": self.normalization,
        }

    def top_ids(
        self,
        user_id: str,
        products: pd.DataFrame,
        history: pd.DataFrame,
        *,
        limit: int = 5,
    ) -> list[tuple[str, float]]:
        """Ranked product ids and hybrid scores, without explanation text."""

        self._bind(products)
        interactions = as_reviews(history)
        seen = _seen(interactions, str(user_id).strip())
        if not seen:
            return []
        channels = self._channels(str(user_id).strip(), interactions, seen)
        content_values = np.asarray(channels["content"], dtype=float)
        collaborative_values = np.asarray(channels["collaborative"], dtype=float)
        evidence = np.asarray(channels["evidence"], dtype=float)
        counts = np.asarray(channels["counts"], dtype=float)
        content_norm, collaborative_norm = normalize_scores(
            content_values,
            collaborative_values,
            self.normalization,
        )
        hybrid = combine_scores(content_norm, collaborative_norm, self.alpha)
        ranking = np.where(np.isfinite(hybrid), hybrid, -np.inf)
        order = np.lexsort((_id_rank(self._universe), -counts, -evidence, -ranking))
        chosen: list[tuple[str, float]] = []
        used: set[str] = set()
        for position in order:
            if not np.isfinite(hybrid[int(position)]):
                continue
            product_id = self._universe[int(position)]
            if product_id in used or product_id in seen or product_id not in self._eligible:
                continue
            used.add(product_id)
            chosen.append((product_id, float(hybrid[int(position)])))
            if len(chosen) >= limit:
                break
        return chosen

    def candidate_channels(
        self,
        user_id: str,
        products: pd.DataFrame,
        history: pd.DataFrame,
    ) -> dict[str, np.ndarray | list[str] | str]:
        """Scores for every eligible product this user has not already rated."""

        user = str(user_id).strip()
        self._bind(products)
        interactions = as_reviews(history)
        seen = _seen(interactions, user)
        channels = self._channels(user, interactions, seen)
        return {
            "product_ids": list(self._universe),
            "content": channels["content"],
            "collaborative": channels["collaborative"],
            "evidence": channels["evidence"],
            "counts": channels["counts"],
            "target_seen": seen,
        }

    def _bind(self, products: pd.DataFrame) -> None:
        token = id(products)
        if token == self._catalog_token:
            return
        self._eligible = _eligible_ids(products)
        self._names = products.set_index("product_id") if not products.empty else pd.DataFrame()
        content_ids = self.content.indexed_product_ids()
        # score_user on an empty user still returns the indexed ids. The dummy
        # user is not a customer.
        collaborative_ids = list(self.collaborative.items)
        universe = tuple(
            sorted(
                product_id
                for product_id in set(content_ids) | set(collaborative_ids)
                if product_id in self._eligible
            )
        )
        content_index = {product_id: index for index, product_id in enumerate(content_ids)}
        self._universe = universe
        self._content_position = np.array(
            [content_index.get(product_id, -1) for product_id in universe],
            dtype=int,
        )
        self._collaborative_position = np.array(
            [self.collaborative.item_index.get(product_id, -1) for product_id in universe],
            dtype=int,
        )
        self._catalog_token = token

    def _channels(
        self,
        user_id: str,
        interactions: pd.DataFrame,
        seen: set[str],
    ) -> dict[str, np.ndarray | list[dict[str, object]]]:
        width = len(self._universe)
        content = np.full(width, np.nan, dtype=np.float32)
        collaborative = np.full(width, np.nan, dtype=np.float32)
        evidence = np.zeros(width, dtype=np.float32)
        counts = np.zeros(width, dtype=np.float32)
        scored = self.content.score_user(user_id, interactions)
        raw_content = scored["scores"]
        if raw_content is not None:
            mask = self._content_position >= 0
            content[mask] = np.asarray(raw_content, dtype=float)[self._content_position[mask]]
        if user_id in self.collaborative.user_index:
            raw_scores, raw_evidence = self.collaborative.explain_user(user_id)
            mask = self._collaborative_position >= 0
            collaborative[mask] = np.asarray(raw_scores, dtype=float)[self._collaborative_position[mask]]
            evidence[mask] = np.asarray(raw_evidence, dtype=float)[self._collaborative_position[mask]]
            counts[mask] = np.asarray(self.collaborative.item_counts, dtype=float)[
                self._collaborative_position[mask]
            ]
        for product_id in seen:
            position = self._position(product_id)
            if position is None:
                continue
            content[position] = np.nan
            collaborative[position] = np.nan
            evidence[position] = 0
            counts[position] = 0
        return {
            "content": content,
            "collaborative": collaborative,
            "evidence": evidence,
            "counts": counts,
            "liked": scored["liked"],
        }

    def _position(self, product_id: str) -> int | None:
        # The universe is sorted, so a binary search avoids a second dict.
        index = int(np.searchsorted(self._universe, product_id))
        if index >= len(self._universe) or self._universe[index] != product_id:
            return None
        return index


def as_reviews(ratings: pd.DataFrame) -> pd.DataFrame:
    """Present explicit ratings to the content model as review interactions."""

    frame = ratings.copy()
    frame["interaction_type"] = "review"
    return frame


def normalize_scores(
    content: np.ndarray,
    collaborative: np.ndarray,
    normalization: str,
) -> tuple[np.ndarray, np.ndarray]:
    """Put the two score vectors on a common 0–1 scale. Missing stays missing."""

    method = _normalization(normalization)
    content_values = _rounded(content)
    collaborative_values = _rounded(collaborative)
    if method == "rating_scale":
        scaled_content = np.full(content_values.shape, np.nan)
        finite = np.isfinite(content_values)
        scaled_content[finite] = np.clip(content_values[finite], 0.0, 1.0)
        scaled_collaborative = np.full(collaborative_values.shape, np.nan)
        finite = np.isfinite(collaborative_values)
        scaled_collaborative[finite] = (np.clip(collaborative_values[finite], 1.0, 5.0) - 1.0) / 4.0
        return scaled_content, scaled_collaborative
    if method == "user_minmax":
        return _minmax(content_values), _minmax(collaborative_values)
    if method == "user_rank":
        return _rank_scale(content_values), _rank_scale(collaborative_values)
    raise PersonalizationDataError(f"Unknown normalization: {normalization}")


def combine_scores(content: np.ndarray, collaborative: np.ndarray, alpha: float) -> np.ndarray:
    """alpha * content + (1 - alpha) * collaborative, with missing as no contribution."""

    weight = _alpha(alpha)
    content_fill = np.where(np.isfinite(content), content, 0.0)
    collaborative_fill = np.where(np.isfinite(collaborative), collaborative, 0.0)
    hybrid = weight * content_fill + (1.0 - weight) * collaborative_fill
    missing = ~np.isfinite(content) & ~np.isfinite(collaborative)
    hybrid = hybrid.astype(float, copy=True)
    hybrid[missing] = np.nan
    return hybrid


def choose_configuration(results: Sequence[Mapping[str, object]]) -> dict[str, object]:
    """Pick normalization and alpha from validation hit rates.

    The highest hit rate wins. A rating-scale result within 0.01 of that hit
    rate is preferred, because that scale uses the 1–5 stars and does not
    depend on the other products in the candidate list. If the hit rates are
    still equal, the smaller alpha is kept. Extra content weight is not added
    when it did not improve validation.
    """

    if not results:
        raise PersonalizationDataError("Alpha tuning needs at least one result.")
    best_hit = max(float(row["hit_rate"]) for row in results)
    band = [row for row in results if float(row["hit_rate"]) >= best_hit - SELECTION_TOLERANCE]
    rating_scale = [row for row in band if row["normalization"] == "rating_scale"]
    pool = rating_scale or band
    top_hit = max(float(row["hit_rate"]) for row in pool)
    tied = [row for row in pool if float(row["hit_rate"]) == top_hit]
    selected = min(tied, key=lambda row: float(row["alpha"]))
    return {
        "normalization": str(selected["normalization"]),
        "alpha": float(selected["alpha"]),
        "hit_rate": float(selected["hit_rate"]),
    }


def sweep_hit_rates(
    users: Iterable[Mapping[str, object]],
    *,
    alphas: Sequence[float] = ALPHAS,
    normalizations: Sequence[str] = NORMALIZATIONS,
    limit: int = HIT_LIMIT,
) -> list[dict[str, object]]:
    """Validation or test hit rate for every normalization and alpha."""

    configs = [(normalization, _alpha(alpha)) for normalization in normalizations for alpha in alphas]
    hits = np.zeros(len(configs), dtype=int)
    considered = 0
    absent = 0
    for user in users:
        target = user.get("target")
        product_ids = [str(product_id) for product_id in user["product_ids"]]
        if target is None:
            continue
        considered += 1
        if target not in product_ids:
            absent += 1
            continue
        position = product_ids.index(str(target))
        content = np.asarray(user["content"], dtype=float)
        collaborative = np.asarray(user["collaborative"], dtype=float)
        evidence = np.asarray(user["evidence"], dtype=float)
        counts = np.asarray(user["counts"], dtype=float)
        if not (np.isfinite(content[position]) or np.isfinite(collaborative[position])):
            absent += 1
        flags = _hits_for_configs(content, collaborative, evidence, counts, product_ids, position, configs, limit)
        hits += flags.astype(int)
    rows = []
    for index, (normalization, alpha) in enumerate(configs):
        rows.append(
            {
                "normalization": normalization,
                "alpha": alpha,
                "hits": int(hits[index]),
                "eligible_rows": considered,
                "unscored_rows": absent,
                "hit_rate": None if considered == 0 else round(float(hits[index] / considered), 6),
                "limit": limit,
            }
        )
    return rows


def _hits_for_configs(
    content: np.ndarray,
    collaborative: np.ndarray,
    evidence: np.ndarray,
    counts: np.ndarray,
    product_ids: list[str],
    target: int,
    configs: Sequence[tuple[str, float]],
    limit: int,
) -> np.ndarray:
    flags = np.zeros(len(configs), dtype=bool)
    grouped: dict[str, list[tuple[int, float]]] = {}
    for index, (normalization, alpha) in enumerate(configs):
        grouped.setdefault(normalization, []).append((index, alpha))
    id_rank = _id_rank(product_ids)
    for normalization, pairs in grouped.items():
        content_norm, collaborative_norm = normalize_scores(content, collaborative, normalization)
        alphas = np.array([alpha for _index, alpha in pairs], dtype=float)
        content_fill = np.where(np.isfinite(content_norm), content_norm, 0.0)
        collaborative_fill = np.where(np.isfinite(collaborative_norm), collaborative_norm, 0.0)
        hybrid = alphas[:, None] * content_fill + (1.0 - alphas[:, None]) * collaborative_fill
        missing = ~np.isfinite(content_norm) & ~np.isfinite(collaborative_norm)
        hybrid[:, missing] = np.nan
        target_score = hybrid[:, target]
        finite = np.isfinite(target_score)
        ranking = np.where(np.isfinite(hybrid), hybrid, -np.inf)
        better_score = ranking > target_score[:, None]
        tied = np.isfinite(hybrid) & (np.abs(ranking - target_score[:, None]) <= 1e-8)
        better_evidence = tied & (evidence[None, :] > evidence[target])
        still = tied & (evidence == evidence[target])
        better_count = still & (counts[None, :] > counts[target])
        still = still & (counts == counts[target])
        better_id = still & (id_rank[None, :] < id_rank[target])
        better = better_score | better_evidence | better_count | better_id
        better[:, target] = False
        in_top = finite & (better.sum(axis=1) < limit)
        for row, (config_index, _alpha_value) in enumerate(pairs):
            flags[config_index] = bool(in_top[row])
    return flags


def _minmax(values: np.ndarray) -> np.ndarray:
    out = np.full(values.shape, np.nan)
    finite = np.isfinite(values)
    if not finite.any():
        return out
    low = float(values[finite].min())
    high = float(values[finite].max())
    if high == low:
        out[finite] = 0.5
    else:
        out[finite] = (values[finite] - low) / (high - low)
    return out


def _rank_scale(values: np.ndarray) -> np.ndarray:
    """Map the highest score to 1 and the lowest to 0. Ties share a rank."""

    out = np.full(values.shape, np.nan)
    finite_positions = np.flatnonzero(np.isfinite(values))
    count = len(finite_positions)
    if count == 0:
        return out
    if count == 1:
        out[finite_positions] = 1.0
        return out
    raw = values[finite_positions]
    order = np.argsort(-raw, kind="mergesort")
    ranks = np.empty(count, dtype=float)
    start = 0
    ordered = raw[order]
    while start < count:
        stop = start + 1
        while stop < count and ordered[stop] == ordered[start]:
            stop += 1
        average = (start + stop - 1) / 2
        ranks[order[start:stop]] = average
        start = stop
    out[finite_positions] = 1.0 - ranks / (count - 1)
    return out


def _reason(
    recommender: HybridRecommender,
    product_id: str,
    liked: list[dict[str, object]],
    seen: set[str],
    content_part: float,
    collaborative_part: float,
) -> str:
    clauses: list[tuple[float, str]] = []
    if content_part > 0 and liked:
        best_name = None
        best_similarity = -1.0
        best_rating = None
        for item in liked:
            similarity = recommender.content.text_similarity(product_id, str(item["product_id"]))
            if similarity > best_similarity:
                best_similarity = similarity
                best_name = item.get("product_name") or item["product_id"]
                best_rating = item.get("rating")
        if best_name is not None and best_similarity > 0:
            if _finite_number(best_rating):
                clauses.append(
                    (
                        content_part,
                        f"it is similar to {best_name}, which you rated {float(best_rating):.0f} stars",
                    )
                )
            else:
                clauses.append((content_part, f"it is similar to {best_name}, which you rated"))
    if collaborative_part > 0 and isinstance(recommender.collaborative, ItemNeighborhood):
        support_name, support_similarity = _item_support(
            recommender.collaborative,
            product_id,
            seen,
            recommender._names,
        )
        if support_name is not None and support_similarity > 0:
            clauses.append(
                (
                    collaborative_part,
                    "it is rated similarly to "
                    f"{support_name} (cosine {support_similarity:.4f}), which you rated",
                )
            )
        elif product_id in recommender.collaborative.item_index:
            mean = recommender.collaborative.item_means[
                recommender.collaborative.item_index[product_id]
            ]
            clauses.append(
                (
                    collaborative_part,
                    f"its average rating is {float(mean):.2f} stars",
                )
            )
    if not clauses:
        return "Recommended from the scores available for this product."
    clauses.sort(key=lambda item: (-item[0], item[1]))
    return "Recommended because " + " and ".join(clause for _weight, clause in clauses) + "."


def _id_rank(product_ids: Sequence[str]) -> np.ndarray:
    order = np.argsort(np.array(product_ids, dtype=str), kind="mergesort")
    rank = np.empty(len(product_ids), dtype=int)
    rank[order] = np.arange(len(product_ids))
    return rank


def _rounded(values: np.ndarray) -> np.ndarray:
    out = np.array(values, dtype=float, copy=True)
    finite = np.isfinite(out)
    out[finite] = np.round(out[finite], 6)
    return out


def _round_or_none(value: float) -> float | None:
    if not np.isfinite(value):
        return None
    return round(float(value), 6)


def _finite_number(value: object) -> bool:
    if isinstance(value, bool) or value is None:
        return False
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return bool(np.isfinite(number))


def _seen(history: pd.DataFrame, user_id: str) -> set[str]:
    if history.empty or "user_id" not in history.columns:
        return set()
    rows = history.loc[history["user_id"].astype(str).eq(user_id), "product_id"]
    return {str(product_id) for product_id in rows if str(product_id).strip()}


def _alpha(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.0 <= float(value) <= 1.0:
        raise PersonalizationDataError("alpha must be between 0 and 1.")
    return float(value)


def _normalization(value: str) -> str:
    if value not in NORMALIZATIONS:
        raise PersonalizationDataError(
            "normalization must be one of: " + ", ".join(NORMALIZATIONS)
        )
    return value
