"""Recommendations from what shoppers do on VEXTRO.

VEXTRO does not sell anything, so there are no purchases of its own. Interest is
read from product views, comparisons, clicks through to a store, saved products,
price alerts and searches. Each action has a weight, and older actions fade with
a half-life.

* content: cosine between a product's text and a profile of the products the
  shopper acted on, plus their searches
* collaborative: item-item cosine over every shopper's actions, shrunk towards
  zero when only a few shoppers link two products
* score: ``alpha`` * content + (1 - alpha) * collaborative
* new products: nobody has acted on them, so their collaborative part is zero; a
  share of each list is kept for the ones whose text matches best

``alpha``, the half-life, the shrinkage and that share are chosen on held-out data by
``personalization.evaluate_behaviour``. A shopper without any action is not given
personalised results; the service says what the list is instead.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.preprocessing import normalize

from personalization.content import ContentIndex, clean_product_text

ML_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ML_ROOT / "artifacts" / "personalization" / "behaviour_config.json"
MODEL_VERSION = "behaviour_v1"
DEFAULT_SETTINGS = {"alpha": 0.75, "half_life_days": 30.0, "new_product_share": 0.0, "shrinkage": 0.0}
LOOKBACK_DAYS = 180
SEARCH_WEIGHT = 1.0
STATED_SEARCH_WEIGHT = 3.0
EVENT_WEIGHTS = {
    "view": 1.0,
    "compare": 2.0,
    "click": 2.0,
    "review": 3.0,
    "wishlist": 4.0,
    "cart": 4.0,
    "purchase": 5.0,
    "verified_purchase": 5.0,
}
BEHAVIOUR_TYPES = frozenset(EVENT_WEIGHTS) - {"review"}
RATING_MULTIPLIERS = {1: 0.0, 2: 0.0, 3: 0.5, 4: 1.0, 5: 1.0}
VERBS = {
    "view": "viewed",
    "compare": "compared",
    "click": "checked the store price of",
    "review": "rated",
    "wishlist": "saved",
    "cart": "added to your cart",
    "purchase": "bought",
    "verified_purchase": "bought",
}
STRENGTH_COLUMNS = ["user_id", "product_id", "strength", "interaction_type"]


def load_settings() -> dict[str, float]:
    """The measured blend and half-life, or the defaults before any evaluation."""

    settings = dict(DEFAULT_SETTINGS)
    if CONFIG_PATH.is_file():
        stored = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        for key in settings:
            if key in stored:
                settings[key] = float(stored[key])
    settings["alpha"] = min(1.0, max(0.0, settings["alpha"]))
    settings["half_life_days"] = max(1.0, settings["half_life_days"])
    settings["new_product_share"] = min(0.5, max(0.0, settings["new_product_share"]))
    settings["shrinkage"] = max(0.0, settings["shrinkage"])
    return settings


def new_product_places(limit: int, share: float) -> int:
    """Places of a list kept for new products, leaving at least one for the rest."""

    return max(0, min(limit - 1, int(limit * share + 0.5)))


def decay(when: object, now: datetime, half_life_days: float) -> float | None:
    """Recency factor of one action; None when it is older than the lookback."""

    stamp = _as_utc(when)
    if stamp is None:
        return 1.0
    age = max(0.0, (now - stamp).total_seconds() / 86_400)
    if age > LOOKBACK_DAYS:
        return None
    return 0.5 ** (age / half_life_days)


def decayed_strengths(
    events: Sequence[Mapping[str, object]],
    *,
    now: datetime,
    half_life_days: float,
) -> pd.DataFrame:
    """Recency-weighted actions summed per shopper and product.

    ``interaction_type`` keeps the strongest action, for the explanation. A
    rating of 1 or 2 adds no interest but still marks the product as seen.
    """

    rows = []
    for event in events:
        kind = str(event.get("interaction_type") or "review")
        weight = EVENT_WEIGHTS.get(kind)
        if weight is None:
            continue
        rating = event.get("rating")
        if rating is not None and not (isinstance(rating, float) and math.isnan(rating)):
            weight *= RATING_MULTIPLIERS.get(int(round(float(rating))), 0.0)
        recency = decay(event.get("timestamp"), now, half_life_days)
        if recency is None:
            continue
        rows.append((str(event["user_id"]), str(event["product_id"]), weight * recency, weight, kind))
    if not rows:
        return pd.DataFrame(columns=STRENGTH_COLUMNS)
    frame = pd.DataFrame(rows, columns=["user_id", "product_id", "strength", "weight", "interaction_type"])
    strongest = frame.sort_values("weight", kind="stable").drop_duplicates(["user_id", "product_id"], keep="last")
    total = frame.groupby(["user_id", "product_id"], as_index=False)["strength"].sum()
    return total.merge(strongest[["user_id", "product_id", "interaction_type"]], on=["user_id", "product_id"])


class BehaviourRanker:
    """Score every catalog product for one shopper from actions and product text."""

    def __init__(
        self, content: ContentIndex, strengths: pd.DataFrame, *, alpha: float, shrinkage: float = 0.0
    ) -> None:
        self.alpha = float(alpha)
        self.shrinkage = float(shrinkage)
        self.ids = content.indexed_product_ids()
        self.position = {product_id: index for index, product_id in enumerate(self.ids)}
        self.vectors = sparse.csr_matrix(content._matrix)  # rows are L2-normalised TF-IDF
        self.vectorizer = content.vectorizer
        known = strengths[strengths["product_id"].isin(list(self.position))]
        users = {user: index for index, user in enumerate(sorted(known["user_id"].unique()))}
        matrix = sparse.csr_matrix(
            (
                np.log1p(known["strength"].to_numpy(dtype=float)),
                (known["user_id"].map(users).to_numpy(), known["product_id"].map(self.position).to_numpy()),
            ),
            shape=(len(users), len(self.ids)),
        )
        self.popularity = np.asarray(matrix.sum(axis=0)).ravel()
        self.columns = sparse.csc_matrix(normalize(matrix, axis=0)) if users else sparse.csc_matrix((0, len(self.ids)))
        self.acted = sparse.csc_matrix((matrix > 0).astype(float)) if users else self.columns
        self.history = {user: group for user, group in strengths.groupby("user_id")}

    def similarity(self, positions: list[int]) -> np.ndarray:
        """Co-occurrence similarity of every product with the given ones.

        With ``shrinkage`` k, the cosine is multiplied by n / (n + k), where n is
        the number of shoppers who acted on both products.
        """

        if self.columns.shape[0] == 0:
            return np.zeros((len(self.ids), len(positions)))
        similarity = (self.columns.T @ self.columns[:, positions]).toarray()
        if self.shrinkage > 0:
            shared = (self.acted.T @ self.acted[:, positions]).toarray()
            similarity *= shared / (shared + self.shrinkage)
        return similarity

    def user_items(self, user_id: object) -> list[tuple[int, float, str]]:
        """(catalog position, weight, strongest action) for the shopper's products."""

        group = self.history.get(str(user_id))
        if group is None:
            return []
        return [
            (self.position[product_id], math.log1p(strength), kind)
            for product_id, strength, kind in zip(group["product_id"], group["strength"], group["interaction_type"])
            if product_id in self.position
        ]

    def seen(self, user_id: object) -> set[str]:
        group = self.history.get(str(user_id))
        return set() if group is None else set(group["product_id"])

    def query_vectors(self, queries: Sequence[tuple[str, float]]) -> list[tuple[sparse.csr_matrix, float, str]]:
        vectors = []
        for text, weight in queries:
            cleaned = clean_product_text(text)
            vector = self.vectorizer.transform([cleaned]) if cleaned else None
            if vector is not None and vector.nnz and weight > 0:
                vectors.append((vector, weight, text))
        return vectors

    def content_scores(self, items: list[tuple[int, float, str]], queries: list) -> np.ndarray:
        profile = sparse.csr_matrix((1, self.vectors.shape[1]))
        for position, weight, _kind in items:
            profile = profile + weight * self.vectors[position]
        for vector, weight, _text in queries:
            profile = profile + weight * vector
        if profile.nnz == 0:
            return np.zeros(len(self.ids))
        return (self.vectors @ normalize(profile).T).toarray().ravel()

    def collaborative_scores(self, items: list[tuple[int, float, str]]) -> np.ndarray:
        liked = [(position, weight) for position, weight, _kind in items if weight > 0]
        if not liked or self.columns.shape[0] == 0:
            return np.zeros(len(self.ids))
        positions = [position for position, _weight in liked]
        weights = np.array([weight for _position, weight in liked])
        return self.similarity(positions) @ weights / weights.sum()

    def scores(self, items: list[tuple[int, float, str]], queries: list) -> np.ndarray:
        return self.alpha * self.content_scores(items, queries) + (1 - self.alpha) * self.collaborative_scores(items)

    def rank(
        self,
        scores: np.ndarray,
        *,
        allowed: set[str],
        exclude: set[str],
        limit: int,
        new_places: int = 0,
    ) -> list[tuple[str, float]]:
        """Best positive scores first; popularity, then catalog order, break ties.

        ``new_places`` of the ``limit`` go to the best-matching products that nobody
        has acted on, if there are any.
        """

        order = np.lexsort((np.arange(len(self.ids)), -self.popularity, -scores))
        order = [
            int(position)
            for position in order
            if scores[position] > 1e-12 and self.ids[position] in allowed and self.ids[position] not in exclude
        ]
        chosen = set(order[: limit - new_places])
        unseen = [position for position in order if self.popularity[position] == 0 and position not in chosen]
        chosen.update(unseen[:new_places])
        remaining = [position for position in order if position not in chosen]
        chosen.update(remaining[: limit - len(chosen)])
        return [(self.ids[position], float(scores[position])) for position in order if position in chosen]

    def explain(
        self,
        product_id: str,
        items: list[tuple[int, float, str]],
        queries: list,
        names: Mapping[str, str],
    ) -> str:
        """Name the action that contributed most to the top recommendation."""

        target = self.position[product_id]
        best_value, best_phrase = 0.0, None
        if items:
            positions = [position for position, _weight, _kind in items]
            similar_text = (self.vectors[positions] @ self.vectors[target].T).toarray().ravel()
            together = self.similarity([target]).ravel()
            for index, (position, weight, kind) in enumerate(items):
                value = weight * (self.alpha * similar_text[index] + (1 - self.alpha) * together[position])
                if value > best_value:
                    name = names.get(self.ids[position], "a similar product")
                    best_value, best_phrase = value, f"you {VERBS.get(kind, 'viewed')} {name}"
        for vector, weight, text in queries:
            value = weight * self.alpha * float((vector @ self.vectors[target].T).toarray()[0, 0])
            if value > best_value:
                best_value, best_phrase = value, f'you searched for "{text}"'
        if best_phrase is None:
            return "Suggested from your recent activity."
        return f"Suggested because {best_phrase}."


def _as_utc(value: object) -> datetime | None:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if isinstance(value, pd.Timestamp):
        value = value.to_pydatetime()
    if not isinstance(value, datetime):
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
