"""Measure request pacing from a Scrapy DEBUG log (proof for rate limiting).

Usage:
    scrapy crawl shophive_tvs -s LOG_LEVEL=DEBUG -s LOG_FILE=run.log -s ITEM_PIPELINES={} -s CLOSESPIDER_PAGECOUNT=30
    python tools/request_timing.py run.log

For every store host it prints how many responses arrived, the gap between
consecutive responses (min / median / p95 / max, seconds), the status codes,
and the rate-limit waits the RetryAfterMiddleware logged.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
import re
from statistics import median
import sys
from urllib.parse import urlsplit

CRAWLED = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) \[scrapy\.core\.engine\] DEBUG: Crawled \((\d{3})\) <\w+ (\S+)>")
WAIT = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) .*?Store answered (\d{3}) for (\S+); waiting (\d+(?:\.\d+)?) s")


def percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(share * (len(ordered) - 1))))]


def summarize(lines: list[str]) -> dict[str, dict]:
    times: dict[str, list[datetime]] = defaultdict(list)
    statuses: dict[str, Counter] = defaultdict(Counter)
    waits: dict[str, list[float]] = defaultdict(list)
    for line in lines:
        if match := CRAWLED.match(line):
            stamp, status, url = match.groups()
            host = urlsplit(url).netloc
            times[host].append(datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S"))
            statuses[host][status] += 1
        elif match := WAIT.match(line):
            _, _, url, seconds = match.groups()
            waits[urlsplit(url).netloc or url].append(float(seconds))
    report = {}
    for host in sorted(set(times) | set(waits)):
        stamps = sorted(times.get(host, []))
        gaps = [(b - a).total_seconds() for a, b in zip(stamps, stamps[1:])]
        report[host] = {
            "responses": len(stamps),
            "span_seconds": (stamps[-1] - stamps[0]).total_seconds() if len(stamps) > 1 else 0,
            "gap_min": min(gaps) if gaps else None,
            "gap_median": median(gaps) if gaps else None,
            "gap_p95": percentile(gaps, 0.95) if gaps else None,
            "gap_max": max(gaps) if gaps else None,
            "statuses": dict(statuses.get(host, {})),
            "rate_limit_waits_seconds": waits.get(host, []),
        }
    return report


def main() -> None:
    lines = Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace").splitlines()
    for host, row in summarize(lines).items():
        print(f"{host}: {row['responses']} responses in {row['span_seconds']:.0f}s; statuses {row['statuses']}")
        if row["gap_median"] is not None:
            print(
                f"  gap between responses: min {row['gap_min']:.0f}s, median {row['gap_median']:.0f}s, "
                f"p95 {row['gap_p95']:.0f}s, max {row['gap_max']:.0f}s"
            )
        if row["rate_limit_waits_seconds"]:
            print(f"  waited after 429/503: {row['rate_limit_waits_seconds']}")


if __name__ == "__main__":
    main()
