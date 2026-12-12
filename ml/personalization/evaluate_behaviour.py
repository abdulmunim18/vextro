"""Choose the behaviour blend and measure it on real shopping data.

VEXTRO has no shopper history yet, so the ranker is checked on the UCI Online
Retail II purchases (UK, 2009-2011), the same ``BehaviourRanker`` the API uses.
Purchases stand in for VEXTRO's views and clicks.

Global time split, so nothing from the future is used:
  history   = the 180 days before a window (the API's lookback)
  validation window = three months that choose the settings
  test window       = the last three months, scored with the chosen settings

Relevant items are products the customer had not bought in the history and then
bought in the window. The catalog holds every product listed by the window's
end, so products with no history (new listings) can only be found by their text.

VEXTRO starts with few shoppers, so each window is also scored as a small site:
only 100 customers' history exists (averaged over five random draws). Alpha, the
half-life and the shrinkage maximise validation NDCG@10 of both sites, each
relative to its best. The share of places kept for new products is then the
largest whose large-site NDCG@10 stays within 2% of keeping none.

    python -m personalization.evaluate_behaviour      (from the ml/ folder)
"""

from __future__ import annotations

import argparse
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from personalization import behaviour
from personalization.content import ContentIndex

ML_ROOT = Path(__file__).resolve().parents[1]
ARTIFACT_DIR = ML_ROOT / "artifacts" / "personalization"
EVALUATION_PATH = ARTIFACT_DIR / "behaviour_evaluation.json"
K = 10
ALPHAS = (0.1, 0.25, 0.5, 0.75)  # above 0, or a search alone would rank nothing
HALF_LIVES = (30.0, 90.0)
SHRINKAGES = (0.0, 10.0)
NEW_SHARES = (0.0, 0.1, 0.2)
NDCG_TOLERANCE = 0.98
WINDOW = pd.Timedelta(days=91)
MAX_USERS = 2000
SMALL_SITE_SHOPPERS = 100
SMALL_SITE_DRAWS = 5
SEED = 42


def default_data_path() -> Path:
    root = os.environ.get("VEXTRO_ML_DATA")
    base = Path(root) if root else ML_ROOT / "datasets"
    return base / "online_retail_ii" / "online_retail_ii.csv.gz"


def load_purchases(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(
        path,
        usecols=["Invoice", "StockCode", "Description", "Quantity", "InvoiceDate", "Price", "CustomerID"],
        dtype={"StockCode": str, "Invoice": str},
    ).dropna(subset=["CustomerID", "Description"])
    frame = frame[(frame["Quantity"] > 0) & (frame["Price"] > 0) & ~frame["Invoice"].str.startswith("C")]
    # Product codes only: drops postage, bank charges and manual adjustments.
    frame = frame[frame["StockCode"].str.fullmatch(r"\d{5}[A-Za-z]?")]
    return pd.DataFrame(
        {
            "user_id": frame["CustomerID"].astype(int).astype(str),
            "product_id": frame["StockCode"].str.upper(),
            "description": frame["Description"].str.strip(),
            "when": pd.to_datetime(frame["InvoiceDate"], utc=True),
        }
    )


def build_split(purchases: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> dict[str, object]:
    history = purchases[(purchases["when"] >= start - pd.Timedelta(days=behaviour.LOOKBACK_DAYS)) & (purchases["when"] < start)]
    window = purchases[(purchases["when"] >= start) & (purchases["when"] < end)]
    listed = purchases[(purchases["when"] >= start - pd.Timedelta(days=behaviour.LOOKBACK_DAYS)) & (purchases["when"] < end)]
    names = listed.groupby("product_id")["description"].agg(lambda values: values.mode().iat[0])
    catalog = pd.DataFrame({"product_id": names.index, "product_name": names.values})
    index = ContentIndex(catalog)
    index.fit(build_neighbors=False)
    bought = history.groupby("user_id")["product_id"].agg(set)
    wanted = window.groupby("user_id")["product_id"].agg(set)
    relevant = {
        user: items - bought[user] for user, items in wanted.items() if user in bought.index and items - bought[user]
    }
    users = sorted(relevant)
    if len(users) > MAX_USERS:
        users = sorted(np.random.default_rng(SEED).choice(users, MAX_USERS, replace=False).tolist())
    new_products = set(window["product_id"]) - set(history["product_id"])
    new_users = {user: items for user, items in wanted.items() if user not in bought.index}
    events = [
        {"user_id": row.user_id, "product_id": row.product_id, "interaction_type": "view", "timestamp": row.when}
        for row in history.itertuples(index=False)
    ]
    return {
        "index": index,
        "events": events,
        "now": start.to_pydatetime(),
        "users": users,
        "relevant": {user: relevant[user] for user in users},
        "new_products": new_products,
        "new_users": new_users,
        "summary": {
            "history_rows": int(len(history)),
            "window_rows": int(len(window)),
            "catalog_products": int(len(catalog)),
            "products_without_history": len(new_products),
            "users_evaluated": len(users),
            "users_without_history": len(new_users),
            "window": [start.date().isoformat(), end.date().isoformat()],
        },
    }


def small_site(split: dict[str, object], draw: int) -> dict[str, object]:
    """The same window when only ``SMALL_SITE_SHOPPERS`` customers have history."""

    users = sorted(
        np.random.default_rng(SEED + draw).choice(split["users"], SMALL_SITE_SHOPPERS, replace=False).tolist()
    )
    chosen = set(users)
    events = [event for event in split["events"] if event["user_id"] in chosen]
    seen = {event["product_id"] for event in events}
    return {
        **split,
        "events": events,
        "users": users,
        "relevant": {user: split["relevant"][user] for user in users},
        "new_products": set(split["index"].indexed_product_ids()) - seen,
    }


def _top(
    ranker: behaviour.BehaviourRanker, scores: np.ndarray, allowed: set[str], seen: set[str], share: float = 0.0
) -> list[str]:
    """The same top-K the API would return."""

    ranked = ranker.rank(
        scores, allowed=allowed, exclude=seen, limit=K, new_places=behaviour.new_product_places(K, share)
    )
    return [product_id for product_id, _score in ranked]


def _measure(rankings: dict[str, list[str]], relevant: dict[str, set[str]], catalog_size: int) -> dict[str, object]:
    precision, recall, ndcg, hits = [], [], [], []
    shown: set[str] = set()
    for user, items in relevant.items():
        top = rankings[user]
        shown.update(top)
        gains = [1.0 if item in items else 0.0 for item in top]
        found = sum(gains)
        precision.append(found / K)
        recall.append(found / len(items))
        ideal = sum(1 / np.log2(position + 2) for position in range(min(K, len(items))))
        ndcg.append(sum(gain / np.log2(position + 2) for position, gain in enumerate(gains)) / ideal)
        hits.append(float(found > 0))
    return {
        "precision@10": round(float(np.mean(precision)), 4),
        "recall@10": round(float(np.mean(recall)), 4),
        "ndcg@10": round(float(np.mean(ndcg)), 4),
        "hit_rate@10": round(float(np.mean(hits)), 4),
        "catalog_coverage": round(len(shown) / catalog_size, 4),
        "_ndcg_per_user": ndcg,
    }


def _new_product_recall(rankings: dict[str, list[str]], relevant: dict[str, set[str]], new: set[str]) -> dict[str, object]:
    values = [
        len(set(rankings[user]) & items & new) / len(items & new)
        for user, items in relevant.items()
        if items & new
    ]
    return {"users": len(values), "recall@10": round(float(np.mean(values)), 4) if values else None}


Setting = tuple[float, float, float]  # alpha, shrinkage, new-product share


def rank_all(split: dict[str, object], half_life: float, settings: list[Setting]) -> dict[object, dict[str, list[str]]]:
    """Top-10 lists for popularity, collaborative only and each setting."""

    strengths = behaviour.decayed_strengths(split["events"], now=split["now"], half_life_days=half_life)
    rankers = {
        shrinkage: behaviour.BehaviourRanker(split["index"], strengths, alpha=0.5, shrinkage=shrinkage)
        for shrinkage in sorted({setting[1] for setting in settings})
    }
    first = next(iter(rankers.values()))
    lists: dict[object, dict[str, list[str]]] = {name: {} for name in ["popularity", *settings]}
    lists.update({("collaborative", shrinkage): {} for shrinkage in rankers})
    allowed = set(first.ids)
    for user in split["users"]:
        items = first.user_items(user)
        seen = first.seen(user)
        content = first.content_scores(items, [])
        collaborative = {shrinkage: ranker.collaborative_scores(items) for shrinkage, ranker in rankers.items()}
        lists["popularity"][user] = _top(first, first.popularity, allowed, seen)
        for shrinkage, scores in collaborative.items():
            lists[("collaborative", shrinkage)][user] = _top(first, scores, allowed, seen)
        for alpha, shrinkage, share in settings:
            blended = alpha * content + (1 - alpha) * collaborative[shrinkage]
            lists[(alpha, shrinkage, share)][user] = _top(first, blended, allowed, seen, share)
    return lists


def _score_sites(
    split: dict[str, object], half_life: float, settings: list[Setting]
) -> tuple[dict[object, float], dict[object, float]]:
    """NDCG@10 of each setting on the large site and on the small ones."""

    size = len(split["index"].indexed_product_ids())
    lists = rank_all(split, half_life, settings)
    large = {setting: _measure(lists[setting], split["relevant"], size)["ndcg@10"] for setting in settings}
    small: dict[object, list[float]] = {setting: [] for setting in settings}
    for draw in range(SMALL_SITE_DRAWS):
        site = small_site(split, draw)
        lists = rank_all(site, half_life, settings)
        for setting in settings:
            small[setting].append(_measure(lists[setting], site["relevant"], size)["ndcg@10"])
    return large, {setting: round(float(np.mean(values)), 4) for setting, values in small.items()}


def _strip(metrics: dict[str, object]) -> dict[str, object]:
    return {key: value for key, value in metrics.items() if not key.startswith("_")}


def _difference(first: list[float], second: list[float], rounds: int = 2000) -> dict[str, object]:
    delta = np.asarray(first) - np.asarray(second)
    generator = np.random.default_rng(SEED)
    means = [delta[generator.integers(0, len(delta), len(delta))].mean() for _ in range(rounds)]
    return {
        "ndcg_difference": round(float(delta.mean()), 4),
        "ci95": [round(float(np.quantile(means, 0.025)), 4), round(float(np.quantile(means, 0.975)), 4)],
    }


def _methods(alpha: float, shrinkage: float, share: float) -> dict[str, object]:
    methods: dict[str, object] = {
        "popularity": "popularity",
        "collaborative (item-item) only": ("collaborative", shrinkage),
        "content only": (1.0, shrinkage, 0.0),
    }
    if share > 0:
        methods["blend without new-product places"] = (alpha, shrinkage, 0.0)
    methods["blend (served)"] = (alpha, shrinkage, share)
    return methods


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m personalization.evaluate_behaviour")
    parser.add_argument("--data", type=Path, default=default_data_path())
    args = parser.parse_args(argv)
    started = time.perf_counter()
    purchases = load_purchases(args.data)
    last = purchases["when"].max()
    test_start = (last - WINDOW).normalize()
    validation_start = (test_start - WINDOW).normalize()

    validation = build_split(purchases, validation_start, test_start)
    print("validation:", validation["summary"], flush=True)
    grid = [(alpha, shrinkage, 0.0) for alpha in ALPHAS for shrinkage in SHRINKAGES]
    large, small = {}, {}
    for half_life in HALF_LIVES:
        large_scores, small_scores = _score_sites(validation, half_life, grid)
        for alpha, shrinkage, _share in grid:
            large[(alpha, half_life, shrinkage)] = large_scores[(alpha, shrinkage, 0.0)]
            small[(alpha, half_life, shrinkage)] = small_scores[(alpha, shrinkage, 0.0)]
        print(f"half-life {half_life:g}: done after {time.perf_counter() - started:.0f}s", flush=True)
    best_large, best_small = max(large.values()), max(small.values())
    alpha, half_life, shrinkage = max(
        large, key=lambda key: (large[key] / best_large + small[key] / best_small, key[0], -key[1])
    )
    print("chosen alpha, half-life, shrinkage:", alpha, half_life, shrinkage, flush=True)

    lists = rank_all(validation, half_life, [(alpha, shrinkage, share) for share in NEW_SHARES])
    size = len(validation["index"].indexed_product_ids())
    share_search = {}
    for share in NEW_SHARES:
        ranked = lists[(alpha, shrinkage, share)]
        share_search[str(share)] = {
            "ndcg@10": _measure(ranked, validation["relevant"], size)["ndcg@10"],
            "new_product_recall@10": _new_product_recall(ranked, validation["relevant"], validation["new_products"])["recall@10"],
        }
    floor = NDCG_TOLERANCE * share_search["0.0"]["ndcg@10"]
    share = max(value for value in NEW_SHARES if share_search[str(value)]["ndcg@10"] >= floor)
    print("new-product share on validation:", share_search, "-> chosen", share, flush=True)

    test = build_split(purchases, test_start, last + pd.Timedelta(seconds=1))
    print("test:", test["summary"], flush=True)
    methods = _methods(alpha, shrinkage, share)
    settings = [key for key in methods.values() if isinstance(key, tuple) and len(key) == 3]
    lists = rank_all(test, half_life, settings)
    size = len(test["index"].indexed_product_ids())
    measured = {label: _measure(lists[key], test["relevant"], size) for label, key in methods.items()}
    cold_items = {
        label: _new_product_recall(lists[key], test["relevant"], test["new_products"]) for label, key in methods.items()
    }

    small_results: dict[str, list[dict[str, object]]] = {label: [] for label in methods}
    for draw in range(SMALL_SITE_DRAWS):
        site = small_site(test, draw)
        site_lists = rank_all(site, half_life, settings)
        for label, key in methods.items():
            small_results[label].append(_strip(_measure(site_lists[key], site["relevant"], size)))
    small_site_metrics = {
        label: {name: round(float(np.mean([row[name] for row in rows])), 4) for name in rows[0]}
        for label, rows in small_results.items()
    }

    # What a customer without any history would be shown: popularity.
    strengths = behaviour.decayed_strengths(test["events"], now=test["now"], half_life_days=half_life)
    ranker = behaviour.BehaviourRanker(test["index"], strengths, alpha=alpha, shrinkage=shrinkage)
    popular = _top(ranker, ranker.popularity, set(ranker.ids), set())
    new_users = dict(test["new_users"])
    new_user_metrics = _strip(_measure({user: popular for user in new_users}, new_users, size)) if new_users else None

    served = "blend (served)"
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": "UCI Online Retail II (UK online gift retailer, 2009-2011), purchases as actions",
        "protocol": (
            "global time split; history is the 180 days before each window; settings chosen on validation NDCG@10 "
            f"of the full site and of sites where only {SMALL_SITE_SHOPPERS} customers have history "
            f"({SMALL_SITE_DRAWS} draws)"
        ),
        "validation": validation["summary"],
        "validation_search_ndcg@10": {
            f"alpha={a} half_life={h:g} shrinkage={s:g}": {"large_site": large[(a, h, s)], "small_site": small[(a, h, s)]}
            for a, h, s in large
        },
        "validation_new_product_share": share_search,
        "chosen": {"alpha": alpha, "half_life_days": half_life, "shrinkage": shrinkage, "new_product_share": share},
        "test": test["summary"],
        "test_metrics": {label: _strip(values) for label, values in measured.items()},
        "test_small_site_metrics": small_site_metrics,
        "test_new_product_recall": cold_items,
        "test_new_users_popularity": new_user_metrics,
        "test_differences": {
            f"served_minus_{label}": _difference(measured[served]["_ndcg_per_user"], values["_ndcg_per_user"])
            for label, values in measured.items()
            if label != served
        },
        "seconds": round(time.perf_counter() - started, 1),
    }
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    EVALUATION_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    behaviour.CONFIG_PATH.write_text(
        json.dumps(
            {**report["chosen"], "chosen_on": "validation NDCG@10, UCI Online Retail II", "generated_at": report["generated_at"]},
            indent=2,
        ),
        encoding="utf-8",
    )
    for label, values in report["test_metrics"].items():
        print(label, values, "| small site:", small_site_metrics[label]["ndcg@10"], flush=True)
    print("chosen", report["chosen"], flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
