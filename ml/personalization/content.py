"""Content-based recommendations from product text.

TF-IDF is the representation used for recommendations. A count-vector
comparison is measured separately and is not treated as accuracy.

Interaction weights follow one rule: an action closer to acquiring the
product receives a higher weight. The numbers are defaults, not learned
parameters. Pass a different map to change them. Omitted keys keep the
default.

Phones and appliances are durable. A product the user has already purchased
is left out, because recommending the same phone again is not useful.
A view is kept in the candidate list: looking at a phone is interest, not
ownership. Set allow_repeat_purchase=True for a catalog where buying the
same item again makes sense.

When a rating is present, 1 and 2 do not enter the profile. Those reviews
are not evidence that the user liked the product. A 3-star rating keeps
half of the interaction weight. A 4 or 5 keeps the full weight. Without a
rating, the interaction-type weight is used as it is.
"""

from __future__ import annotations

import json
import math
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import CountVectorizer, TfidfVectorizer

from personalization.prepare import PersonalizationDataError

DEFAULT_INTERACTION_WEIGHTS: dict[str, float] = {
    "view": 1.0,
    "click": 2.0,
    "review": 3.0,
    "wishlist": 4.0,
    "cart": 4.0,
    "verified_purchase": 5.0,
    "purchase": 5.0,
}
DEFAULT_RATING_MULTIPLIERS: dict[int, float] = {1: 0.0, 2: 0.0, 3: 0.5, 4: 1.0, 5: 1.0}
PURCHASE_TYPES = frozenset({"purchase", "verified_purchase"})
ACTION_WORDS = {
    "view": "viewed",
    "click": "clicked",
    "review": "reviewed",
    "wishlist": "saved",
    "cart": "added to your cart",
    "verified_purchase": "purchased",
    "purchase": "purchased",
}
TOKEN_PATTERN = r"(?u)\b[a-z0-9]+\b"
NON_TEXT = re.compile(r"[^a-z0-9]+")
FULL_MATRIX_LIMIT = 1500


class ContentIndex:
    """TF-IDF product vectors and the recommendations they support."""

    def __init__(
        self,
        products: pd.DataFrame,
        *,
        weights: Mapping[str, float] | None = None,
        rating_multipliers: Mapping[int, float] | None = None,
        allow_repeat_purchase: bool = False,
        min_df: int = 2,
        ngram_range: tuple[int, int] = (1, 2),
        neighbor_count: int = 10,
        neighbor_chunk_size: int = 256,
        max_features: int | None = None,
    ) -> None:
        self.products = _prepare_products(products)
        self.weights = _weight_map(DEFAULT_INTERACTION_WEIGHTS, weights)
        self.rating_multipliers = _rating_map(rating_multipliers)
        self.allow_repeat_purchase = allow_repeat_purchase
        self.neighbor_count = neighbor_count
        self.neighbor_chunk_size = neighbor_chunk_size
        self.min_df = min_df
        self.ngram_range = ngram_range
        self.max_features = max_features
        self.vectorizer: TfidfVectorizer | None = None
        self.count_vectorizer: CountVectorizer | None = None
        self._matrix = None
        self._eligible = pd.Series(dtype=bool)
        self._position: dict[str, int] = {}
        self._neighbors: dict[str, list[dict[str, object]]] = {}
        self.unrepresented: list[str] = []
        self.invalid_products: list[str] = []
        self.comparison: dict[str, object] = {}
        self.category_in_documents = False

    def fit(self, *, build_neighbors: bool = True) -> ContentIndex:
        documents, represented, skipped, include_category = _documents(self.products)
        self.category_in_documents = include_category
        self.unrepresented = skipped
        if not documents:
            raise PersonalizationDataError("No product has text that can be vectorized.")
        effective_min_df = 1 if len(documents) < 40 else self.min_df
        self.vectorizer = TfidfVectorizer(
            token_pattern=TOKEN_PATTERN,
            stop_words="english",
            ngram_range=self.ngram_range,
            min_df=effective_min_df,
            max_features=self.max_features,
            sublinear_tf=True,
        )
        matrix = self.vectorizer.fit_transform(documents)
        self._matrix = matrix
        self._ids = list(represented)
        self._position = {product_id: index for index, product_id in enumerate(represented)}
        self.invalid_products = (
            self.products.loc[~self.products["eligible"], "product_id"].astype(str).tolist()
        )
        if not build_neighbors:
            self.count_vectorizer = None
            self._neighbors = {}
            self.comparison = {"neighbors_built": False}
            return self
        self.count_vectorizer = CountVectorizer(
            token_pattern=TOKEN_PATTERN,
            stop_words="english",
            ngram_range=self.ngram_range,
            min_df=effective_min_df,
            max_features=self.max_features,
        )
        counts = self.count_vectorizer.fit_transform(documents)
        self._neighbors = _neighbor_map(
            represented,
            matrix,
            self.neighbor_count,
            self.neighbor_chunk_size,
        )
        self.comparison = _representation_comparison(
            self.products,
            represented,
            matrix,
            counts,
            self.neighbor_count,
            self.neighbor_chunk_size,
        )
        return self

    def similar_products(self, product_id: str, limit: int = 5) -> list[dict[str, object]]:
        if self._matrix is None:
            raise PersonalizationDataError("Fit the index before asking for similar products.")
        neighbors = self._neighbors.get(str(product_id), [])
        return neighbors[:limit]

    def recommend(
        self,
        user_id: str,
        interactions: pd.DataFrame,
        *,
        limit: int = 5,
    ) -> dict[str, object]:
        if self._matrix is None or self.vectorizer is None:
            raise PersonalizationDataError("Fit the index before recommending.")
        user = str(user_id).strip()
        if not user:
            raise PersonalizationDataError("user_id is required.")
        required = {"user_id", "product_id", "interaction_type"}
        missing = required - set(interactions.columns)
        if missing:
            raise PersonalizationDataError(
                "The interaction table is missing: " + ", ".join(sorted(missing))
            )
        history = interactions.loc[interactions["user_id"].astype(str).eq(user)].copy()
        if history.empty:
            return _empty_result(user, "no_interactions")
        profile, status, excluded, ignored, liked = self._profile(history)
        if profile is None:
            result = _empty_result(user, status)
            result["excluded_product_ids"] = excluded
            result["ignored_interaction_types"] = ignored
            return result
        scores = (self._matrix @ profile.T).toarray().ravel()
        ranked = np.argsort(scores)[::-1]
        recommendations: list[dict[str, object]] = []
        for position in ranked:
            product_id = self._position_to_id(position)
            if product_id in excluded:
                continue
            if not self._is_eligible(product_id):
                continue
            score = float(scores[position])
            if score <= 0:
                break
            recommendations.append(
                {
                    "product_id": product_id,
                    "product_name": self._field(product_id, "product_name"),
                    "brand": self._field(product_id, "brand"),
                    "score": round(score, 6),
                    "reason": self._reason(position, liked),
                }
            )
            if len(recommendations) >= limit:
                break
        result_status = "ready" if recommendations else "no_similar_products"
        return {
            "user_id": user,
            "profile_status": result_status,
            "recommendations": recommendations,
            "excluded_product_ids": excluded,
            "ignored_interaction_types": ignored,
        }

    def indexed_product_ids(self) -> list[str]:
        if self._matrix is None:
            raise PersonalizationDataError("Fit the index before reading its products.")
        return list(self._ids)

    def score_user(self, user_id: str, interactions: pd.DataFrame) -> dict[str, object]:
        """Cosine of the user's profile against every indexed product.

        Scores line up with ``product_ids``. A user with no positive ratings
        gets ``scores`` None. Reviewed products stay in the vector; the
        caller decides whether a product the user already rated is eligible.
        """

        if self._matrix is None or self.vectorizer is None:
            raise PersonalizationDataError("Fit the index before scoring.")
        user = str(user_id).strip()
        if not user:
            raise PersonalizationDataError("user_id is required.")
        required = {"user_id", "product_id", "interaction_type"}
        missing = required - set(interactions.columns)
        if missing:
            raise PersonalizationDataError(
                "The interaction table is missing: " + ", ".join(sorted(missing))
            )
        history = interactions.loc[interactions["user_id"].astype(str).eq(user)].copy()
        product_ids = list(self._ids)
        if history.empty:
            return {
                "user_id": user,
                "profile_status": "no_interactions",
                "scores": None,
                "product_ids": product_ids,
                "liked": [],
            }
        profile, status, _excluded, _ignored, liked = self._profile(history)
        public_liked = [
            {key: value for key, value in item.items() if key != "vector"} for item in liked
        ]
        if profile is None:
            return {
                "user_id": user,
                "profile_status": status,
                "scores": None,
                "product_ids": product_ids,
                "liked": public_liked,
            }
        scores = (self._matrix @ profile.T).toarray().ravel()
        return {
            "user_id": user,
            "profile_status": "ready",
            "scores": scores,
            "product_ids": product_ids,
            "liked": public_liked,
        }

    def score_text(self, text: str) -> np.ndarray | None:
        """Cosine between a piece of text and every indexed product.

        The vectorizer already L2-normalizes rows. Stop words and an empty
        query return None. Scores line up with ``indexed_product_ids``.
        """

        if self.vectorizer is None or self._matrix is None:
            raise PersonalizationDataError("Fit the index before scoring text.")
        cleaned = clean_product_text(text)
        if not cleaned:
            return None
        query = self.vectorizer.transform([cleaned])
        if query.nnz == 0:
            return None
        return (self._matrix @ query.T).toarray().ravel()

    def score_indexed_product(self, product_id: str) -> np.ndarray | None:
        """Cosine between one indexed product and the others. The product itself is missing."""

        if self._matrix is None:
            raise PersonalizationDataError("Fit the index before scoring.")
        position = self._position.get(str(product_id))
        if position is None:
            return None
        scores = (self._matrix @ self._matrix[position].T).toarray().ravel()
        scores[position] = np.nan
        return scores

    def text_similarity(self, candidate_id: str, liked_id: str) -> float:
        """Cosine between two indexed products. Missing ids return 0."""

        if self._matrix is None:
            raise PersonalizationDataError("Fit the index before scoring.")
        left = self._position.get(str(candidate_id))
        right = self._position.get(str(liked_id))
        if left is None or right is None:
            return 0.0
        return float(self._matrix[left].multiply(self._matrix[right]).sum())

    def _profile(
        self,
        history: pd.DataFrame,
    ) -> tuple[object, str, list[str], list[str], list[dict[str, object]]]:
        excluded: list[str] = []
        ignored: list[str] = []
        vectors = []
        weights: list[float] = []
        liked: list[dict[str, object]] = []
        seen_excluded: set[str] = set()
        for record in history.to_dict("records"):
            interaction_type = str(record.get("interaction_type", "")).strip()
            product_id = str(record.get("product_id", "")).strip()
            if interaction_type not in self.weights:
                if interaction_type and interaction_type not in ignored:
                    ignored.append(interaction_type)
                continue
            if (
                not self.allow_repeat_purchase
                and interaction_type in PURCHASE_TYPES
                and product_id not in seen_excluded
            ):
                excluded.append(product_id)
                seen_excluded.add(product_id)
            position = self._position.get(product_id)
            if position is None:
                continue
            multiplier = _rating_multiplier(record.get("rating"), self.rating_multipliers)
            weight = self.weights[interaction_type] * multiplier
            if weight <= 0:
                continue
            vectors.append(self._matrix[position])
            weights.append(weight)
            liked.append(
                {
                    "product_id": product_id,
                    "product_name": self._field(product_id, "product_name"),
                    "brand": self._field(product_id, "brand"),
                    "interaction_type": interaction_type,
            "weight": weight,
            "rating": record.get("rating"),
            "vector": self._matrix[position],
        }
            )
        if not vectors:
            known = any(
                str(record.get("product_id", "")).strip() in self._position
                for record in history.to_dict("records")
            )
            status = "no_positive_interactions" if known else "no_known_products"
            return None, status, excluded, ignored, []
        stacked = vectors[0] * weights[0]
        for vector, weight in zip(vectors[1:], weights[1:], strict=True):
            stacked = stacked + vector * weight
        dense_norm = float(np.linalg.norm(stacked.toarray()))
        if dense_norm == 0 or math.isclose(dense_norm, 0.0):
            return None, "no_similar_products", excluded, ignored, []
        return stacked / dense_norm, "ready", excluded, ignored, liked

    def _reason(self, candidate: int, liked: list[dict[str, object]]) -> str:
        contributions: list[tuple[float, float, dict[str, object]]] = []
        candidate_vector = self._matrix[candidate]
        for item in liked:
            similarity = float(candidate_vector.multiply(item["vector"]).sum())
            contributions.append((float(item["weight"]) * similarity, similarity, item))
        contributions.sort(key=lambda pair: (-pair[0], -pair[1], str(pair[2]["product_id"])))
        closest = contributions[0][2]
        verb = ACTION_WORDS.get(str(closest["interaction_type"]), "interacted with")
        if str(closest["product_id"]) == self._ids[candidate]:
            return f"Recommended because you {verb} this product."
        brand_weight: dict[str, float] = defaultdict(float)
        brand_products: dict[str, set[str]] = defaultdict(set)
        brand_verb_weight: dict[tuple[str, str], float] = defaultdict(float)
        total = 0.0
        for item in liked:
            brand = item["brand"]
            weight = float(item["weight"])
            total += weight
            if not brand:
                continue
            brand_weight[str(brand)] += weight
            brand_products[str(brand)].add(str(item["product_id"]))
            brand_verb_weight[(str(brand), str(item["interaction_type"]))] += weight
        candidate_brand = self._field(self._ids[candidate], "brand")
        if total > 0 and brand_weight and candidate_brand:
            top_brand = max(brand_weight, key=lambda brand: (brand_weight[brand], brand))
            if (
                str(candidate_brand) == top_brand
                and len(brand_products[top_brand]) >= 2
                and brand_weight[top_brand] / total >= 0.5
            ):
                verb_key = max(
                    (
                        (kind, brand_verb_weight[(top_brand, kind)])
                        for kind in ACTION_WORDS
                        if brand_verb_weight[(top_brand, kind)] > 0
                    ),
                    key=lambda item: (item[1], item[0]),
                )[0]
                action = ACTION_WORDS[verb_key]
                return f"Recommended because you {action} several {top_brand} products."
        same_brand = [
            (similarity, item)
            for _contribution, similarity, item in contributions
            if item["brand"] and candidate_brand and str(item["brand"]) == str(candidate_brand)
        ]
        if same_brand:
            _similarity, matched = max(
                same_brand,
                key=lambda pair: (pair[0], str(pair[1]["product_id"])),
            )
            matched_verb = ACTION_WORDS.get(str(matched["interaction_type"]), "interacted with")
            if str(matched["product_id"]) == self._ids[candidate]:
                return f"Recommended because you {matched_verb} this product."
            return (
                f"Recommended because it is similar to {matched['product_name']}, "
                f"which you {matched_verb}."
            )
        name = closest["product_name"]
        return f"Recommended because it is similar to {name}, which you {verb}."

    def _position_to_id(self, position: int) -> str:
        return self._ids[position]

    def _is_eligible(self, product_id: str) -> bool:
        rows = self.products.loc[self.products["product_id"].eq(product_id), "eligible"]
        return bool(rows.iloc[0]) if not rows.empty else False

    def _field(self, product_id: str, field: str) -> object:
        rows = self.products.loc[self.products["product_id"].eq(product_id), field]
        if rows.empty:
            return None
        value = rows.iloc[0]
        if value is None or (isinstance(value, float) and math.isnan(value)):
            return None
        return value


def clean_product_text(value: object) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    cleaned = NON_TEXT.sub(" ", str(value).lower())
    return " ".join(cleaned.split())


def build_product_document(row: Mapping[str, object], *, include_category: bool) -> str:
    parts = [
        clean_product_text(row.get("product_name")),
        clean_product_text(row.get("brand")),
        clean_product_text(row.get("description")),
        clean_product_text(row.get("specifications")),
    ]
    if include_category:
        parts.append(clean_product_text(row.get("category")))
    return " ".join(part for part in parts if part)


def run_cell_phone_demonstration(
    products: pd.DataFrame,
    destination: Path,
) -> dict[str, object]:
    """Fit the public catalog and save neighbors plus labeled synthetic users."""

    index = ContentIndex(products)
    index.fit()
    examples = {
        "users_are_synthetic": True,
        "products_are": "amazon_cell_phones_public_catalog",
        "note": (
            "The users below are method examples. They are not VEXTRO customers "
            "and they are not people in the Amazon review file. The review file "
            "has display names, not user ids."
        ),
        "examples": _synthetic_examples(index, products),
    }
    neighbor_rows = [
        {
            "product_id": product_id,
            "neighbor_id": neighbor["product_id"],
            "similarity": neighbor["similarity"],
            "rank": rank,
        }
        for product_id, neighbors in index._neighbors.items()
        for rank, neighbor in enumerate(neighbors, start=1)
    ]
    destination.mkdir(parents=True, exist_ok=True)
    _write(destination / "content_comparison.json", index.comparison)
    _write(destination / "content_recommendations.json", examples)
    pd.DataFrame(neighbor_rows).to_csv(destination / "content_neighbors.csv", index=False)
    spotlight = _spotlight(index, products)
    _write(destination / "content_similarity_examples.json", spotlight)
    return {"comparison": index.comparison, "examples": examples, "spotlight": spotlight}


def _synthetic_examples(index: ContentIndex, products: pd.DataFrame) -> list[dict[str, object]]:
    chosen = {
        brand: list(group["product_id"].head(4))
        for brand, group in products.groupby("brand", sort=True)
    }
    samsung = chosen.get("Samsung", [])
    motorola = chosen.get("Motorola", [])
    nokia = chosen.get("Nokia", [])
    histories = [
        (
            "synthetic-many",
            [
                *_purchases("synthetic-many", samsung[:3]),
                _event("synthetic-many", motorola[0], "view") if motorola else None,
            ],
        ),
        (
            "synthetic-one",
            [_event("synthetic-one", nokia[0], "verified_purchase")] if nokia else [],
        ),
        ("synthetic-none", []),
        (
            "synthetic-missing-product",
            [_event("synthetic-missing-product", "NOT-A-PRODUCT", "verified_purchase")],
        ),
    ]
    results = []
    for user_id, events in histories:
        frame = pd.DataFrame([event for event in events if event is not None])
        if frame.empty:
            frame = pd.DataFrame(columns=["user_id", "product_id", "interaction_type", "timestamp", "source", "rating"])
        recommendation = index.recommend(user_id, frame, limit=5)
        recommendation["history_source"] = "synthetic_method_demonstration"
        recommendation["history"] = frame.to_dict("records")
        results.append(recommendation)
    return results


def _spotlight(index: ContentIndex, products: pd.DataFrame) -> dict[str, object]:
    picks = []
    for brand in ("Motorola", "OnePlus", "Samsung"):
        rows = products.loc[products["brand"].eq(brand)]
        if rows.empty:
            continue
        product_id = str(rows.iloc[0]["product_id"])
        picks.append(
            {
                "product_id": product_id,
                "product_name": rows.iloc[0]["product_name"],
                "brand": brand,
                "neighbors": index.similar_products(product_id, limit=5),
            }
        )
    return {
        "representation": "tfidf",
        "catalog_products": int(len(products)),
        "represented_products": len(index._position),
        "unrepresented_products": index.unrepresented,
        "missing_text_fields": ["description", "specifications"],
        "category": "Cell Phones",
        "category_used_in_tfidf": False,
        "category_reason": "Every product has the same dataset category, so the category token cannot separate products.",
        "examples": picks,
    }


def _purchases(user_id: str, product_ids: Sequence[str]) -> list[dict[str, object]]:
    return [_event(user_id, product_id, "verified_purchase") for product_id in product_ids]


def _event(user_id: str, product_id: str, interaction_type: str) -> dict[str, object]:
    return {
        "user_id": user_id,
        "product_id": product_id,
        "interaction_type": interaction_type,
        "timestamp": "2024-01-01T00:00:00Z",
        "source": "synthetic_method_demonstration",
        "rating": None,
    }


def _documents(products: pd.DataFrame) -> tuple[list[str], list[str], list[str], bool]:
    categories = {
        str(value).strip().lower()
        for value in products["category"].dropna().tolist()
        if str(value).strip()
    }
    include_category = len(categories) > 1
    documents: list[str] = []
    represented: list[str] = []
    skipped: list[str] = []
    for record in products.to_dict("records"):
        if not record["eligible"]:
            continue
        document = build_product_document(record, include_category=include_category)
        if not document:
            skipped.append(str(record["product_id"]))
            continue
        documents.append(document)
        represented.append(str(record["product_id"]))
    return documents, represented, skipped, include_category


def _neighbor_map(
    product_ids: Sequence[str],
    matrix,
    neighbor_count: int,
    chunk_size: int,
) -> dict[str, list[dict[str, object]]]:
    indexes, scores = top_k_cosine(matrix, neighbor_count, chunk_size)
    neighbors: dict[str, list[dict[str, object]]] = {}
    for row, product_id in enumerate(product_ids):
        pairs = []
        for column, score in zip(indexes[row], scores[row], strict=True):
            if score <= 0:
                continue
            pairs.append(
                {
                    "product_id": product_ids[int(column)],
                    "similarity": round(float(score), 6),
                }
            )
        neighbors[product_id] = pairs
    return neighbors


def top_k_cosine(
    matrix,
    neighbor_count: int,
    chunk_size: int,
    full_matrix_limit: int = FULL_MATRIX_LIMIT,
) -> tuple[np.ndarray, np.ndarray]:
    """Largest cosine neighbors. The diagonal is removed.

    A catalog of a few hundred products uses one block. A larger catalog is
    scored in chunks so the full square matrix is not stored.
    """

    dense = matrix.toarray()
    norms = np.linalg.norm(dense, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    normalized = dense / norms
    count = normalized.shape[0]
    width = min(neighbor_count, max(count - 1, 0))
    if width == 0:
        return np.zeros((count, 0), dtype=int), np.zeros((count, 0))
    chosen_index = np.zeros((count, width), dtype=int)
    chosen_score = np.zeros((count, width))
    step = count if count <= full_matrix_limit else max(1, chunk_size)
    for start in range(0, count, step):
        stop = min(start + step, count)
        block = normalized[start:stop] @ normalized.T
        for local, row in enumerate(range(start, stop)):
            block[local, row] = -1.0
        picked = np.argpartition(block, -width, axis=1)[:, -width:]
        for local in range(stop - start):
            picked_scores = block[local, picked[local]]
            order = np.lexsort((picked[local], -picked_scores))
            columns = picked[local, order]
            chosen_index[start + local] = columns
            chosen_score[start + local] = block[local, columns]
    return chosen_index, chosen_score


def _representation_comparison(
    products: pd.DataFrame,
    represented: Sequence[str],
    tfidf_matrix,
    count_matrix,
    neighbor_count: int,
    chunk_size: int,
) -> dict[str, object]:
    brand = products.set_index("product_id")["brand"]
    tfidf_neighbors, _ = top_k_cosine(tfidf_matrix, min(5, neighbor_count), chunk_size)
    count_neighbors, _ = top_k_cosine(count_matrix, min(5, neighbor_count), chunk_size)
    tfidf_rate, tfidf_base, tfidf_used = _brand_agreement(represented, tfidf_neighbors, brand)
    count_rate, count_base, count_used = _brand_agreement(represented, count_neighbors, brand)
    return {
        "recommendation_representation": "tfidf",
        "comparison_representation": "count",
        "measure": "share of the five nearest products that have the same brand",
        "measure_is_not": "This is not accuracy. There is no human similarity judgment.",
        "products_compared": tfidf_used,
        "tfidf_same_brand_rate": tfidf_rate,
        "count_same_brand_rate": count_rate,
        "same_brand_base_rate": tfidf_base,
        "count_base_rate": count_base,
        "products_in_vectors": len(represented),
        "tfidf_terms": int(tfidf_matrix.shape[1]),
        "count_terms": int(count_matrix.shape[1]),
    }


def _brand_agreement(
    product_ids: Sequence[str],
    neighbor_indexes: np.ndarray,
    brand: pd.Series,
) -> tuple[float | None, float | None, int]:
    counts = brand.dropna().astype(str).value_counts().to_dict()
    rates: list[float] = []
    bases: list[float] = []
    catalog_size = len(product_ids)
    for row, product_id in enumerate(product_ids):
        label = brand.get(product_id)
        if label is None or (isinstance(label, float) and math.isnan(label)):
            continue
        label = str(label)
        if counts.get(label, 0) < 5:
            continue
        neighbors = [product_ids[int(column)] for column in neighbor_indexes[row]]
        if not neighbors:
            continue
        matches = 0
        for neighbor in neighbors:
            neighbor_brand = brand.get(neighbor)
            if neighbor_brand is not None and str(neighbor_brand) == label:
                matches += 1
        rates.append(matches / len(neighbors))
        bases.append((counts[label] - 1) / (catalog_size - 1))
    if not rates:
        return None, None, 0
    return round(float(np.mean(rates)), 6), round(float(np.mean(bases)), 6), len(rates)


def _prepare_products(products: pd.DataFrame) -> pd.DataFrame:
    required = {"product_id", "product_name"}
    missing = required - set(products.columns)
    if missing:
        raise PersonalizationDataError("The product table is missing: " + ", ".join(sorted(missing)))
    frame = products.copy()
    for column in ("brand", "category", "description", "specifications", "price"):
        if column not in frame.columns:
            frame[column] = None
    if "is_active" not in frame.columns:
        frame["is_active"] = True
    if "is_available" not in frame.columns:
        frame["is_available"] = True
    frame["product_id"] = frame["product_id"].map(lambda value: "" if value is None else str(value).strip())
    frame = frame.loc[frame["product_id"].ne("")].drop_duplicates("product_id")
    frame["eligible"] = frame.apply(_eligible, axis=1)
    return frame.reset_index(drop=True)


def _eligible(row: pd.Series) -> bool:
    name = row.get("product_name")
    if name is None or (isinstance(name, float) and math.isnan(name)) or not str(name).strip():
        return False
    if row.get("is_active") is False:
        return False
    if row.get("is_available") is False:
        return False
    price = row.get("price")
    if price is not None and not (isinstance(price, float) and math.isnan(price)):
        try:
            if float(price) <= 0:
                return False
        except (TypeError, ValueError):
            return False
    return True


def _weight_map(defaults: Mapping[str, float], override: Mapping[str, float] | None) -> dict[str, float]:
    merged = dict(defaults)
    if override is not None:
        merged.update(override)
    for name, value in merged.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or float(value) < 0:
            raise PersonalizationDataError(f"The weight for {name} must be zero or greater.")
    return {name: float(value) for name, value in merged.items()}


def _rating_map(override: Mapping[int, float] | None) -> dict[int, float]:
    merged = dict(DEFAULT_RATING_MULTIPLIERS)
    if override is not None:
        for star, value in override.items():
            if int(star) not in range(1, 6):
                raise PersonalizationDataError("Rating multipliers cover stars 1 through 5.")
            merged[int(star)] = value
    for star, value in merged.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or float(value) < 0:
            raise PersonalizationDataError(f"The multiplier for {star} stars must be zero or greater.")
    return {star: float(value) for star, value in merged.items()}


def _rating_multiplier(value: object, multipliers: Mapping[int, float]) -> float:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return 1.0
    try:
        star = int(value)
    except (TypeError, ValueError):
        return 1.0
    if star not in multipliers:
        return 1.0
    return multipliers[star]


def _empty_result(user_id: str, status: str) -> dict[str, object]:
    return {
        "user_id": user_id,
        "profile_status": status,
        "recommendations": [],
        "excluded_product_ids": [],
        "ignored_interaction_types": [],
    }


def _write(path: Path, payload: dict[str, object]) -> None:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
