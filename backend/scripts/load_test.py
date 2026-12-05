"""Measure API response times with several simultaneous users (R16).

Each simulated user requests the given pages one after another; all users
run at the same time. Prints p50 / p95 / max per path and the error count.
Run against a backend that is not crawling, from backend/:

    python -m scripts.load_test --users 20 --rounds 5
    python -m scripts.load_test --base http://127.0.0.1:8000 --path "/api/v1/products?page=2"
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from statistics import median
import time
import urllib.error
import urllib.request

DEFAULT_PATHS = [
    "/api/v1/products?page=1",
    "/api/v1/products?page=1&category_slug=mobile-phones",
    "/api/v1/products?page=1&search=samsung",
    "/api/v1/products?page=3&sort_by=price_asc",
]


def percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(share * (len(ordered) - 1))))]


def one_user(base: str, paths: list[str], rounds: int) -> list[tuple[str, float, int]]:
    results = []
    for _ in range(rounds):
        for path in paths:
            started = time.perf_counter()
            try:
                with urllib.request.urlopen(base + path, timeout=60) as response:
                    response.read()
                    status = response.status
            except urllib.error.HTTPError as error:
                status = error.code
            except OSError:
                status = 0
            results.append((path, time.perf_counter() - started, status))
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--users", type=int, default=20)
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--path", action="append", help="path to request; repeat for more (default: product list pages)")
    parser.add_argument("--json", help="also write the summary to this file")
    args = parser.parse_args()
    paths = args.path or DEFAULT_PATHS

    one_user(args.base, paths, 1)  # warm-up: caches and connection pool
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.users) as pool:
        batches = list(pool.map(lambda _: one_user(args.base, paths, args.rounds), range(args.users)))
    wall = time.perf_counter() - started

    by_path: dict[str, list[float]] = defaultdict(list)
    errors: dict[str, int] = defaultdict(int)
    for batch in batches:
        for path, seconds, status in batch:
            by_path[path].append(seconds)
            if status != 200:
                errors[path] += 1
    summary = {
        "users": args.users, "rounds": args.rounds, "wall_seconds": round(wall, 1),
        "requests": sum(len(v) for v in by_path.values()),
        "paths": {
            path: {
                "p50_ms": round(median(times) * 1000), "p95_ms": round(percentile(times, 0.95) * 1000),
                "max_ms": round(max(times) * 1000), "errors": errors[path],
            }
            for path, times in by_path.items()
        },
    }
    print(f"{args.users} users x {args.rounds} rounds, {summary['requests']} requests in {summary['wall_seconds']}s")
    for path, row in summary["paths"].items():
        print(f"  {path}: p50 {row['p50_ms']} ms, p95 {row['p95_ms']} ms, max {row['max_ms']} ms, errors {row['errors']}")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(summary, handle, indent=2)


if __name__ == "__main__":
    main()
