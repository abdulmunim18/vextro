"""The timing report reads Scrapy DEBUG lines and the rate-limit waits."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from request_timing import summarize  # noqa: E402


def test_gaps_statuses_and_waits_per_host() -> None:
    lines = [
        "2026-12-03 16:00:00 [scrapy.core.engine] DEBUG: Crawled (200) <GET https://a.pk/x> (referer: None)",
        "2026-12-03 16:00:02 [scrapy.core.engine] DEBUG: Crawled (200) <GET https://a.pk/y> (referer: None)",
        "2026-12-03 16:00:03 [scrapy.core.engine] DEBUG: Crawled (429) <GET https://b.pk/c> (referer: None)",
        "2026-12-03 16:00:03 [telemart_tvs] WARNING: Store answered 429 for https://b.pk/c; waiting 60 s as it asked (retry 1 of 3).",
        "2026-12-03 16:00:07 [scrapy.core.engine] DEBUG: Crawled (200) <GET https://a.pk/z> (referer: None)",
    ]
    report = summarize(lines)
    assert report["a.pk"]["responses"] == 3
    assert (report["a.pk"]["gap_min"], report["a.pk"]["gap_max"]) == (2, 5)
    assert report["b.pk"]["statuses"] == {"429": 1}
    assert report["b.pk"]["rate_limit_waits_seconds"] == [60.0]
