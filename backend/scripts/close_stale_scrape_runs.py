"""Close scrape runs left marked "running" by a crawl that never finished.

    python scripts/close_stale_scrape_runs.py                    # started over 6 hours ago
    python scripts/close_stale_scrape_runs.py --max-age-hours 12
    python scripts/close_stale_scrape_runs.py --dry-run          # list them, change nothing

A crawl that is killed, crashes or loses the backend never reports that it
finished, so its row stays "running" and the operations dashboard shows a
crawl that stopped long ago. Starting a new crawl closes the old rows of
that platform only; this closes them for every platform, marking each one
failed with a note that VEXTRO closed it.
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import app.models  # noqa: E402, F401  (registers every table)
from app.core.database import SessionLocal  # noqa: E402
from app.models.scrape_run import ScrapeRun  # noqa: E402
from app.repositories.scrape_monitoring_repository import (  # noqa: E402
    ScrapeMonitoringRepository,
)
from app.services.scrape_monitoring_service import (  # noqa: E402
    ScrapeMonitoringService,
)


def close_stale_runs(
    session: Session,
    *,
    max_age_hours: int = ScrapeMonitoringService.STALE_RUN_HOURS,
    dry_run: bool = False,
) -> list[ScrapeRun]:
    """Mark every run still "running" after ``max_age_hours`` as failed.

    Returns those runs. With ``dry_run`` nothing is changed.
    """

    stale_runs = ScrapeMonitoringRepository.list_stale_running_runs(
        session,
        started_before=datetime.now(UTC) - timedelta(hours=max_age_hours),
    )
    if dry_run or not stale_runs:
        return stale_runs

    ScrapeMonitoringService().reconcile_stale_runs(
        session,
        max_age_hours=max_age_hours,
    )
    session.commit()
    return stale_runs


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--max-age-hours",
        type=int,
        default=ScrapeMonitoringService.STALE_RUN_HOURS,
        help="close runs that started more than this many hours ago (default %(default)s)",
    )
    parser.add_argument("--dry-run", action="store_true", help="list the runs, change nothing")
    arguments = parser.parse_args()
    if arguments.max_age_hours < 1:
        parser.error("--max-age-hours must be at least 1, so a crawl running now is never closed.")

    with SessionLocal() as session:
        stale_runs = close_stale_runs(
            session,
            max_age_hours=arguments.max_age_hours,
            dry_run=arguments.dry_run,
        )
        verb = "Would close" if arguments.dry_run else "Closed"
        print(f"{verb} {len(stale_runs)} scrape runs still running after {arguments.max_age_hours} hours.")
        for run in stale_runs:
            print(f"- run {run.id}: {run.platform} ({run.trigger_type}), started {run.started_at:%Y-%m-%d %H:%M}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
