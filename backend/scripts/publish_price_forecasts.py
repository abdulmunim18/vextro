"""Publish price forecasts computed from the captured price history.

    python scripts/publish_price_forecasts.py              # real captures only
    python scripts/publish_price_forecasts.py --dry-run    # compute, write nothing
    python scripts/publish_price_forecasts.py --include-test-data --product-id 1

A variant needs at least 28 days of recent history for a 7-day forecast
(56 for 14 days, 120 for 30). Variants without that are listed as skipped.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import app.models  # noqa: E402, F401  (registers every table)
from app.core.database import SessionLocal  # noqa: E402
from app.services.price_forecast_publisher import publish_forecasts  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--max-horizon", type=int, default=14, choices=(7, 14, 30))
    parser.add_argument("--include-test-data", action="store_true", help="also use demo and seeded prices")
    parser.add_argument("--product-id", type=int)
    parser.add_argument("--dry-run", action="store_true")
    arguments = parser.parse_args()

    with SessionLocal() as session:
        report = publish_forecasts(
            session,
            max_horizon=arguments.max_horizon,
            include_test_data=arguments.include_test_data,
            product_id=arguments.product_id,
            dry_run=arguments.dry_run,
        )

    verb = "Would publish" if arguments.dry_run else "Published"
    print(f"{verb} {len(report.published)} forecasts; skipped {len(report.skipped)} variants.")
    for horizon, model in sorted(report.selected_models.items()):
        count = sum(1 for value in report.published.values() if value == horizon)
        print(f"- {horizon}-day forecasts: {count}, model chosen on past data: {model}")
    reasons = Counter(
        reason.split(" (")[0] if reason.startswith("latest") else reason for reason in report.skipped.values()
    )
    for reason, count in reasons.most_common(5):
        print(f"- skipped {count}: {reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
