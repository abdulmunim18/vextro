"""Re-read the PriceOye pages whose stored reviews have an unchecked rating.

Until 3 Dec 2026 the PriceOye parser stored every review as 5 stars. The
next normal PriceOye crawl corrects them (see docs/review-data-foundation.md).
This script does it now, reading only the product pages that have such
reviews, through the normal targeted spider run and ingestion API.

Run from backend/ while a backend is serving the ingestion API:

    python -m scripts.refresh_priceoye_reviews                 (dry run: counts)
    python -m scripts.refresh_priceoye_reviews --apply         (crawls)
    python -m scripts.reanalyze_reviews --apply                (then re-score)

Set VEXTRO_API_URL when the backend is not on http://127.0.0.1:8000. The
spiders keep their normal pacing (one request at a time, store Retry-After
honoured): about two requests per page, roughly 40 minutes for 1,200 pages.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from sqlalchemy import distinct, select

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.platform import Platform
from app.models.product_listing import ProductListing
from app.models.raw_review import RawReview

SCRAPER_ROOT = Path(__file__).resolve().parents[2] / "vextro_scraper"
# PriceOye spider per URL folder (vextro_scraper/spiders/priceoye_spider.py).
SPIDERS = {
    "mobiles": "priceoye_smartphones",
    "tablets": "priceoye_tablets",
    "smart-watches": "priceoye_smartwatches",
    "wireless-earbuds": "priceoye_audio",
    "laptops": "priceoye_laptops",
    "ac": "priceoye_acs",
    "led-tv": "priceoye_tvs",
    "refrigerators": "priceoye_fridges",
}


def pages_to_refresh() -> dict[str, list[str]]:
    with SessionLocal() as session:
        urls = session.scalars(
            select(distinct(ProductListing.product_url))
            .join(RawReview, RawReview.product_listing_id == ProductListing.id)
            .join(Platform, Platform.id == RawReview.platform_id)
            .where(Platform.code == "priceoye", ~RawReview.raw_metadata.has_key("rating_source"))
        ).all()
    grouped: dict[str, list[str]] = {}
    for url in sorted(urls):
        folder = url.split("priceoye.pk/", 1)[-1].split("/", 1)[0]
        grouped.setdefault(SPIDERS.get(folder, f"unknown:{folder}"), []).append(url.split("?", 1)[0])
    return grouped


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--apply", action="store_true", help="crawl the pages (default is a dry run)")
    args = parser.parse_args()

    grouped = pages_to_refresh()
    for spider, urls in grouped.items():
        print(f"{spider}: {len(urls)} pages")
    print(f"total: {sum(len(urls) for urls in grouped.values())} pages")
    if not args.apply:
        print("dry run: nothing fetched. Add --apply to crawl.")
        return

    # Same key source as scripts/start-vextro-scheduler.ps1: the backend's settings.
    env = {
        **os.environ,
        "VEXTRO_SCRAPE_TRIGGER": "manual",
        "INGESTION_API_KEY": os.environ.get("INGESTION_API_KEY") or (settings.ingestion_api_key or ""),
    }
    for spider, urls in grouped.items():
        if spider.startswith("unknown:"):
            print(f"skipped {len(urls)} pages in {spider}: no spider for that folder")
            continue
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as handle:
            handle.write("\n".join(urls))
        print(f"\n{spider}: reading {len(urls)} pages", flush=True)
        try:
            subprocess.run(
                [sys.executable, "-m", "scrapy", "crawl", spider, "-a", f"product_urls_file={handle.name}",
                 "-s", "LOG_LEVEL=WARNING"],
                cwd=SCRAPER_ROOT,
                env=env,
                check=False,
            )
        finally:
            os.unlink(handle.name)
    left = sum(len(urls) for spider, urls in pages_to_refresh().items() if not spider.startswith("unknown:"))
    print(f"\npages still holding unchecked ratings: {left}")
    print("Next: python -m scripts.reanalyze_reviews --apply")


if __name__ == "__main__":
    main()
