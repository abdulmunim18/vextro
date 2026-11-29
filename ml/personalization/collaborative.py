"""User-based, item-based, and explicit matrix-factorization recommenders.

The matrix stores explicit star ratings. An empty cell is an unobserved
pair, not a score of zero. The view, click, and purchase weights from the
content model are not used here, because this file does not contain those
events.

Item-based and user-based models use cosine similarity of user-mean-centered
ratings. Matrix factorization uses biased stochastic gradient descent on the
observed ratings only. Missing ratings are not trained as zeros.

A user with no ratings cannot receive a collaborative recommendation. A
product with no training ratings has no factors and no neighbors, so it is
not recommended. Neither case is solved by collaborative filtering.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import sparse

from personalization.content import top_k_cosine
from personalization.prepare import PersonalizationDataError

NEIGHBORS = 40
FACTORS = 8
FACTOR_EPOCHS = 20
FACTOR_LEARNING_RATE = 0.01
FACTOR_REGULARIZATION = 0.05
HIT_RATE_LIMIT = 5


class CollaborativeModel:
    """A fitted scorer that can rank products for one user."""

    name = "collaborative"

    def __init__(self) -> None:
        self.user_index: dict[str, int] = {}
        self.item_index: dict[str, int] = {}
        self.users: list[str] = []
        self.items: list[str] = []
        self.global_mean = 0.0
        self.user_means = np.zeros(0)
        self.item_means = np.zeros(0)
        self.item_counts = np.zeros(0)
        self._raw: sparse.csr_matrix | None = None

    def fit(self, ratings: pd.DataFrame) -> CollaborativeModel:
        raise NotImplementedError

    def score_user(self, user_id: str) -> np.ndarray:
        raise NotImplementedError

    def explain_user(self, user_id: str) -> tuple[np.ndarray, np.ndarray]:
        """Predicted ratings and how many neighbor ratings support each one."""

        return self.score_user(user_id), np.zeros(len(self.items))

    def predict_one(self, user_id: str, product_id: str) -> float:
        if user_id not in self.user_index or product_id not in self.item_index:
            return self.global_mean
        scores = self.score_user(user_id)
        return float(scores[self.item_index[product_id]])


class ItemNeighborhood(CollaborativeModel):
    """Predict from the user's ratings of similar products."""

    name = "item_based"

    def __init__(self, neighbors: int = NEIGHBORS) -> None:
        super().__init__()
        self.neighbors = neighbors
        self.neighbor_index = np.zeros((0, 0), dtype=int)
        self.neighbor_similarity = np.zeros((0, 0))
        self._raw: sparse.csr_matrix | None = None

    def fit(self, ratings: pd.DataFrame) -> ItemNeighborhood:
        raw, centered, means, item_means, item_counts = _matrices(ratings)
        _adopt(self, ratings, means, item_means, item_counts)
        self._raw = raw
        indexes, scores = top_k_cosine(centered.T.tocsr(), self.neighbors, chunk_size=256)
        self.neighbor_index = indexes
        self.neighbor_similarity = np.clip(scores, 0, None)
        self._inverse = [[] for _item in self.items]
        for item in range(len(self.items)):
            for neighbor, similarity in zip(
                self.neighbor_index[item],
                self.neighbor_similarity[item],
                strict=True,
            ):
                if similarity > 0:
                    self._inverse[int(neighbor)].append((item, float(similarity)))
        return self

    def score_user(self, user_id: str) -> np.ndarray:
        scores, _evidence = self.explain_user(user_id)
        return scores

    def explain_user(self, user_id: str) -> tuple[np.ndarray, np.ndarray]:
        scores = self.item_means.copy()
        evidence = np.zeros(len(self.items))
        position = self.user_index.get(user_id)
        if position is None or self._raw is None:
            return np.clip(scores, 1, 5), evidence
        rated = self._raw.getrow(position)
        total = np.zeros(len(self.items))
        weight = np.zeros(len(self.items))
        for item, rating in zip(rated.indices.tolist(), rated.data.tolist(), strict=True):
            for target, similarity in self._inverse[int(item)]:
                total[target] += similarity * float(rating)
                weight[target] += similarity
                evidence[target] += 1
        mask = weight > 0
        scores[mask] = total[mask] / weight[mask]
        return np.clip(scores, 1, 5), evidence


class UserNeighborhood(CollaborativeModel):
    """Predict from users with similar mean-centered ratings."""

    name = "user_based"

    def __init__(self, neighbors: int = NEIGHBORS) -> None:
        super().__init__()
        self.neighbors = neighbors
        self.neighbor_index = np.zeros((0, 0), dtype=int)
        self.neighbor_similarity = np.zeros((0, 0))
        self._raw: sparse.csr_matrix | None = None

    def fit(self, ratings: pd.DataFrame) -> UserNeighborhood:
        raw, centered, means, item_means, item_counts = _matrices(ratings)
        _adopt(self, ratings, means, item_means, item_counts)
        self._raw = raw
        indexes, scores = top_k_cosine(centered, self.neighbors, chunk_size=256)
        self.neighbor_index = indexes
        self.neighbor_similarity = np.clip(scores, 0, None)
        return self

    def score_user(self, user_id: str) -> np.ndarray:
        scores, _evidence = self.explain_user(user_id)
        return scores

    def explain_user(self, user_id: str) -> tuple[np.ndarray, np.ndarray]:
        position = self.user_index.get(user_id)
        baseline = self.user_means[position] if position is not None else self.global_mean
        evidence = np.zeros(len(self.items))
        if position is None or self._raw is None:
            return np.clip(np.full(len(self.items), baseline), 1, 5), evidence
        total = np.zeros(len(self.items))
        weight = np.zeros(len(self.items))
        for neighbor, similarity in zip(
            self.neighbor_index[position],
            self.neighbor_similarity[position],
            strict=True,
        ):
            if similarity <= 0:
                continue
            rated = self._raw.getrow(int(neighbor))
            centered = rated.data - self.user_means[int(neighbor)]
            total[rated.indices] += float(similarity) * centered
            weight[rated.indices] += float(similarity)
            evidence[rated.indices] += 1
        predicted = np.full(len(self.items), baseline)
        mask = weight > 0
        predicted[mask] = baseline + total[mask] / weight[mask]
        return np.clip(predicted, 1, 5), evidence


class ExplicitFactorizer(CollaborativeModel):
    """Biased factorization trained only on observed ratings."""

    name = "matrix_factorization"

    def __init__(
        self,
        factors: int = FACTORS,
        epochs: int = FACTOR_EPOCHS,
        learning_rate: float = FACTOR_LEARNING_RATE,
        regularization: float = FACTOR_REGULARIZATION,
        seed: int = 42,
    ) -> None:
        super().__init__()
        self.factors = factors
        self.epochs = epochs
        self.learning_rate = learning_rate
        self.regularization = regularization
        self.seed = seed
        self.user_factors = np.zeros((0, factors))
        self.item_factors = np.zeros((0, factors))
        self.user_bias = np.zeros(0)
        self.item_bias = np.zeros(0)
        self.training_rmse: list[float] = []

    def fit(self, ratings: pd.DataFrame) -> ExplicitFactorizer:
        raw, _centered, means, item_means, item_counts = _matrices(ratings)
        _adopt(self, ratings, means, item_means, item_counts)
        self._raw = raw
        generator = np.random.default_rng(self.seed)
        scale = 0.1
        self.user_factors = generator.normal(0, scale, (len(self.users), self.factors))
        self.item_factors = generator.normal(0, scale, (len(self.items), self.factors))
        self.user_bias = np.zeros(len(self.users))
        self.item_bias = np.zeros(len(self.items))
        values = raw.data
        row_numbers = np.repeat(np.arange(raw.shape[0]), np.diff(raw.indptr))
        column_numbers = raw.indices
        order = np.arange(len(values))
        for _epoch in range(self.epochs):
            generator.shuffle(order)
            squared = 0.0
            for index in order:
                user = int(row_numbers[index])
                item = int(column_numbers[index])
                prediction = self._raw_prediction(user, item)
                error = float(values[index]) - prediction
                user_vector = self.user_factors[user].copy()
                item_vector = self.item_factors[item].copy()
                self.user_bias[user] += self.learning_rate * (
                    error - self.regularization * self.user_bias[user]
                )
                self.item_bias[item] += self.learning_rate * (
                    error - self.regularization * self.item_bias[item]
                )
                self.user_factors[user] += self.learning_rate * (
                    error * item_vector - self.regularization * user_vector
                )
                self.item_factors[item] += self.learning_rate * (
                    error * user_vector - self.regularization * item_vector
                )
                squared += error * error
            self.training_rmse.append(math.sqrt(squared / len(values)))
        return self

    def score_user(self, user_id: str) -> np.ndarray:
        position = self.user_index.get(user_id)
        if position is None:
            return np.full(len(self.items), self.global_mean)
        scores = (
            self.global_mean
            + self.user_bias[position]
            + self.item_bias
            + self.item_factors @ self.user_factors[position]
        )
        return np.clip(scores, 1, 5)

    def _raw_prediction(self, user: int, item: int) -> float:
        return float(
            self.global_mean
            + self.user_bias[user]
            + self.item_bias[item]
            + self.user_factors[user] @ self.item_factors[item]
        )


class PopularityBaseline(CollaborativeModel):
    """Rank by how many people rated the product, and predict its mean."""

    name = "popularity"

    def fit(self, ratings: pd.DataFrame) -> PopularityBaseline:
        raw, _centered, means, item_means, item_counts = _matrices(ratings)
        _adopt(self, ratings, means, item_means, item_counts)
        self._raw = raw
        return self

    def score_user(self, user_id: str) -> np.ndarray:
        return self.item_means.copy()

    def rank_score(self) -> np.ndarray:
        return self.item_counts.astype(float)


def recommend_for_user(
    model: CollaborativeModel,
    user_id: str,
    products: pd.DataFrame,
    history: pd.DataFrame,
    *,
    limit: int = 5,
) -> dict[str, object]:
    """Rank eligible products the user has not already rated."""

    user = str(user_id).strip()
    if not user:
        raise PersonalizationDataError("user_id is required.")
    seen = set()
    if not history.empty and "user_id" in history.columns:
        seen = set(history.loc[history["user_id"].astype(str).eq(user), "product_id"].astype(str))
    if user not in model.user_index or not seen:
        return {
            "user_id": user,
            "profile_status": "no_interactions",
            "recommendations": [],
            "cold_start": True,
        }
    eligible = _eligible_ids(products)
    scores, evidence = model.explain_user(user)
    primary = model.rank_score() if isinstance(model, PopularityBaseline) else scores
    # Equal predictions are not ordered by product id. More neighbor evidence
    # comes first, then products that more people have rated.
    order = np.lexsort(
        (
            np.arange(len(primary)),
            -model.item_counts.astype(float),
            -evidence.astype(float),
            -primary,
        )
    )
    names = products.set_index("product_id") if not products.empty else pd.DataFrame()
    recommendations = []
    for position in order:
        product_id = model.items[int(position)]
        if product_id in seen or product_id not in eligible:
            continue
        support_name, support_similarity = _item_support(model, product_id, seen, names)
        recommendations.append(
            {
                "product_id": product_id,
                "product_name": _lookup(names, product_id, "product_name"),
                "brand": _lookup(names, product_id, "brand"),
                "score": round(float(scores[int(position)]), 6),
                "supporting_ratings": int(evidence[int(position)]),
                "item_rating_count": int(model.item_counts[int(position)]),
                "support_similarity": (
                    None if support_similarity <= 0 else round(support_similarity, 6)
                ),
                "reason": _reason(
                    model,
                    product_id,
                    seen,
                    names,
                    int(evidence[int(position)]),
                    support_name,
                    support_similarity,
                ),
            }
        )
        if len(recommendations) >= limit:
            break
    status = "ready" if recommendations else "no_eligible_products"
    return {
        "user_id": user,
        "profile_status": status,
        "recommendations": recommendations,
        "cold_start": False,
    }


def evaluate_rating_predictions(
    model: CollaborativeModel,
    test: pd.DataFrame,
) -> dict[str, float | int | None]:
    if test.empty:
        return {"rows": 0, "rmse": None, "mae": None}
    errors = []
    for record in test.to_dict("records"):
        predicted = model.predict_one(str(record["user_id"]), str(record["product_id"]))
        errors.append(float(record["rating"]) - predicted)
    array = np.array(errors)
    return {
        "rows": int(len(array)),
        "rmse": round(float(np.sqrt(np.mean(array * array))), 6),
        "mae": round(float(np.mean(np.abs(array))), 6),
    }


def evaluate_hit_rate(
    model: CollaborativeModel,
    test: pd.DataFrame,
    products: pd.DataFrame,
    *,
    limit: int = HIT_RATE_LIMIT,
) -> dict[str, float | int | None]:
    """Count how often the held-out product is in the top list.

    The candidate list is every eligible catalog product the user did not
    rate in training. A held-out product that is not eligible is reported
    separately and is not called a hit.
    """

    if test.empty:
        return {"rows": 0, "eligible_rows": 0, "hits": 0, "hit_rate": None}
    eligible = _eligible_ids(products)
    hits = 0
    considered = 0
    absent = 0
    for record in test.to_dict("records"):
        product_id = str(record["product_id"])
        if product_id not in eligible:
            continue
        considered += 1
        if product_id not in model.item_index:
            absent += 1
        # The held-out item must be hidden. Training history is every other
        # rating this evaluation already removed from the model.
        result = recommend_for_user(
            model,
            str(record["user_id"]),
            products,
            _training_history(model, str(record["user_id"]), product_id),
            limit=limit,
        )
        found = any(item["product_id"] == product_id for item in result["recommendations"])
        hits += int(found)
    return {
        "rows": int(len(test)),
        "eligible_rows": considered,
        "hits": hits,
        "hit_rate": None if considered == 0 else round(hits / considered, 6),
        "absent_from_model": absent,
        "limit": limit,
    }


def interaction_sample(ratings: pd.DataFrame, users: int = 12, products: int = 12) -> pd.DataFrame:
    """A small explicit-rating grid. Missing pairs stay missing."""

    if ratings.empty:
        return pd.DataFrame()
    active_products = (
        ratings.groupby("product_id").size().sort_values(ascending=False).head(products).index
    )
    overlap = ratings.loc[ratings["product_id"].isin(active_products)]
    active_users = overlap.groupby("user_id").size().sort_values(ascending=False).head(users).index
    sample = ratings.loc[
        ratings["user_id"].isin(active_users) & ratings["product_id"].isin(active_products)
    ]
    grid = sample.pivot_table(
        index="user_id",
        columns="product_id",
        values="rating",
        aggfunc="mean",
    )
    return grid.reindex(index=active_users, columns=active_products)


def _matrices(
    ratings: pd.DataFrame,
) -> tuple[sparse.csr_matrix, sparse.csr_matrix, np.ndarray, np.ndarray, np.ndarray]:
    if ratings.empty:
        raise PersonalizationDataError("Collaborative filtering needs at least one rating.")
    users = sorted(ratings["user_id"].astype(str).unique())
    items = sorted(ratings["product_id"].astype(str).unique())
    user_index = {user: index for index, user in enumerate(users)}
    item_index = {item: index for index, item in enumerate(items)}
    rows = ratings["user_id"].astype(str).map(user_index).to_numpy()
    columns = ratings["product_id"].astype(str).map(item_index).to_numpy()
    values = ratings["rating"].astype(float).to_numpy()
    raw = sparse.csr_matrix((values, (rows, columns)), shape=(len(users), len(items)))
    raw = raw.tocsr()
    counts = np.diff(raw.indptr)
    sums = np.asarray(raw.sum(axis=1)).ravel()
    means = np.divide(sums, counts, out=np.zeros(len(users)), where=counts > 0)
    centered_values = raw.data - means[np.repeat(np.arange(len(users)), counts)]
    centered = sparse.csr_matrix((centered_values, raw.indices, raw.indptr), shape=raw.shape)
    item_sums = np.asarray(raw.sum(axis=0)).ravel()
    item_counts = np.diff(raw.tocsc().indptr)
    item_means = np.divide(item_sums, item_counts, out=np.full(len(items), float(values.mean())), where=item_counts > 0)
    raw._model_users = users
    raw._model_items = items
    raw._model_user_index = user_index
    raw._model_item_index = item_index
    raw._global_mean = float(values.mean())
    return raw, centered, means, item_means, item_counts


def _training_history(model: CollaborativeModel, user_id: str, hidden_product: str) -> pd.DataFrame:
    position = model.user_index.get(user_id)
    if position is None or not hasattr(model, "_raw") or model._raw is None:
        return pd.DataFrame(columns=["user_id", "product_id", "rating"])
    rated = model._raw.getrow(position)
    rows = []
    for item, rating in zip(rated.indices.tolist(), rated.data.tolist(), strict=True):
        product_id = model.items[int(item)]
        if product_id == hidden_product:
            continue
        rows.append({"user_id": user_id, "product_id": product_id, "rating": float(rating)})
    return pd.DataFrame(rows, columns=["user_id", "product_id", "rating"])


def _eligible_ids(products: pd.DataFrame) -> set[str]:
    if products.empty or "product_name" not in products.columns:
        return set()
    name = products["product_name"]
    keep = name.notna() & name.astype(str).str.strip().ne("")
    if "is_active" in products.columns:
        keep = keep & products["is_active"].ne(False)
    if "is_available" in products.columns:
        keep = keep & products["is_available"].ne(False)
    if "price" in products.columns:
        price = pd.to_numeric(products["price"], errors="coerce")
        keep = keep & (price.isna() | (price > 0))
    return set(products.loc[keep, "product_id"].astype(str))


def _lookup(frame: pd.DataFrame, product_id: str, column: str) -> object:
    if frame.empty or column not in frame.columns or product_id not in frame.index:
        return None
    value = frame.at[product_id, column]
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def _item_support(
    model: CollaborativeModel,
    product_id: str,
    seen: set[str],
    names: pd.DataFrame,
) -> tuple[str | None, float]:
    if not isinstance(model, ItemNeighborhood) or product_id not in model.item_index:
        return None, 0.0
    item = model.item_index[product_id]
    best_similarity = 0.0
    best_name = None
    for neighbor, similarity in zip(
        model.neighbor_index[item],
        model.neighbor_similarity[item],
        strict=True,
    ):
        if similarity <= best_similarity:
            continue
        neighbor_id = model.items[int(neighbor)]
        if neighbor_id not in seen:
            continue
        best_similarity = float(similarity)
        best_name = _lookup(names, neighbor_id, "product_name") or neighbor_id
    return best_name, best_similarity


def _reason(
    model: CollaborativeModel,
    product_id: str,
    seen: set[str],
    names: pd.DataFrame,
    evidence: int,
    support_name: str | None,
    support_similarity: float,
) -> str:
    if isinstance(model, ItemNeighborhood):
        if support_name is not None:
            return (
                "Recommended because it is rated similarly to "
                f"{support_name} (cosine {support_similarity:.4f}), which you rated."
            )
        return "Recommended because people who rated similar products rated this one."
    if isinstance(model, UserNeighborhood):
        if evidence == 1:
            return "Recommended because 1 user with similar ratings also rated this product."
        if evidence > 1:
            return (
                "Recommended because "
                f"{evidence} users with similar ratings also rated this product."
            )
        return "Recommended because people with similar ratings also rated this product."
    if isinstance(model, ExplicitFactorizer):
        return "Recommended because the rating factors learned from other users point to this product."
    return "Recommended because many people rated this product."


def save_collaborative_model(model: CollaborativeModel, destination: Path) -> None:
    """Save the fitted model so a later run can score the same users."""

    destination.mkdir(parents=True, exist_ok=True)
    summary = {
        "model": model.name,
        "users": len(model.users),
        "products": len(model.items),
        "global_mean": model.global_mean,
        "neighbors": int(getattr(model, "neighbors", 0)),
        "factors": int(getattr(model, "factors", 0)),
        "epochs": int(getattr(model, "epochs", 0)),
        "learning_rate": float(getattr(model, "learning_rate", 0)),
        "regularization": float(getattr(model, "regularization", 0)),
        "seed": int(getattr(model, "seed", 0)),
    }
    (destination / "collaborative_model.json").write_text(
        json.dumps(summary, indent=2),
        encoding="utf-8",
    )
    arrays: dict[str, np.ndarray] = {
        "user_means": model.user_means,
        "item_means": model.item_means,
        "item_counts": model.item_counts,
    }
    if hasattr(model, "neighbor_index"):
        arrays["neighbor_index"] = model.neighbor_index
        arrays["neighbor_similarity"] = model.neighbor_similarity
    if hasattr(model, "user_factors"):
        arrays["user_factors"] = model.user_factors
        arrays["item_factors"] = model.item_factors
        arrays["user_bias"] = model.user_bias
        arrays["item_bias"] = model.item_bias
    np.savez_compressed(destination / "collaborative_model.npz", **arrays)
    if model._raw is not None:
        sparse.save_npz(destination / "collaborative_ratings.npz", model._raw)
    pd.DataFrame({"user_id": model.users}).to_csv(destination / "collaborative_users.csv", index=False)
    pd.DataFrame({"product_id": model.items}).to_csv(
        destination / "collaborative_products.csv",
        index=False,
    )


def load_collaborative_model(directory: Path) -> CollaborativeModel:
    """Load a model written by save_collaborative_model."""

    summary = json.loads((directory / "collaborative_model.json").read_text(encoding="utf-8"))
    name = summary["model"]
    if name == "item_based":
        model: CollaborativeModel = ItemNeighborhood(neighbors=int(summary["neighbors"]))
    elif name == "user_based":
        model = UserNeighborhood(neighbors=int(summary["neighbors"]))
    elif name == "matrix_factorization":
        model = ExplicitFactorizer(
            factors=int(summary["factors"]),
            epochs=int(summary["epochs"]),
            learning_rate=float(summary["learning_rate"]),
            regularization=float(summary["regularization"]),
            seed=int(summary["seed"]),
        )
    elif name == "popularity":
        model = PopularityBaseline()
    else:
        raise PersonalizationDataError(f"Unknown collaborative model: {name}")
    model.users = pd.read_csv(directory / "collaborative_users.csv")["user_id"].astype(str).tolist()
    model.items = pd.read_csv(directory / "collaborative_products.csv")["product_id"].astype(str).tolist()
    model.user_index = {user: index for index, user in enumerate(model.users)}
    model.item_index = {item: index for index, item in enumerate(model.items)}
    model.global_mean = float(summary["global_mean"])
    arrays = np.load(directory / "collaborative_model.npz")
    model.user_means = arrays["user_means"]
    model.item_means = arrays["item_means"]
    model.item_counts = arrays["item_counts"]
    if "neighbor_index" in arrays:
        model.neighbor_index = arrays["neighbor_index"]
        model.neighbor_similarity = arrays["neighbor_similarity"]
    if "user_factors" in arrays:
        model.user_factors = arrays["user_factors"]
        model.item_factors = arrays["item_factors"]
        model.user_bias = arrays["user_bias"]
        model.item_bias = arrays["item_bias"]
    ratings_path = directory / "collaborative_ratings.npz"
    model._raw = sparse.load_npz(ratings_path) if ratings_path.exists() else None
    if isinstance(model, ItemNeighborhood):
        model._inverse = [[] for _item in model.items]
        for item in range(len(model.items)):
            for neighbor, similarity in zip(
                model.neighbor_index[item],
                model.neighbor_similarity[item],
                strict=True,
            ):
                if similarity > 0:
                    model._inverse[int(neighbor)].append((item, float(similarity)))
    return model


def _adopt(
    model: CollaborativeModel,
    ratings: pd.DataFrame,
    means: np.ndarray,
    item_means: np.ndarray,
    item_counts: np.ndarray,
) -> None:
    users = sorted(ratings["user_id"].astype(str).unique())
    items = sorted(ratings["product_id"].astype(str).unique())
    model.users = users
    model.items = items
    model.user_index = {user: index for index, user in enumerate(users)}
    model.item_index = {item: index for index, item in enumerate(items)}
    model.user_means = means
    model.item_means = item_means
    model.item_counts = item_counts
    model.global_mean = float(ratings["rating"].mean())
