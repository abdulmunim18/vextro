"""The admin script that closes scrape runs a crawl never finished."""

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.models.scrape_run import ScrapeRun
from scripts.close_stale_scrape_runs import close_stale_runs


def _run(session: Session, *, hours_ago: float, status: str = "running") -> ScrapeRun:
    run = ScrapeRun(
        platform="daraz",
        spider_name="daraz_test",
        status=status,
        trigger_type="test",
        parser_version="test",
        started_at=datetime.now(UTC) - timedelta(hours=hours_ago),
    )
    session.add(run)
    session.flush()
    return run


def test_runs_stuck_past_the_timeout_are_marked_failed(database_session: Session) -> None:
    stuck = _run(database_session, hours_ago=7)
    current = _run(database_session, hours_ago=1)
    finished = _run(database_session, hours_ago=10, status="completed")
    database_session.commit()
    ids = {stuck.id, current.id, finished.id}

    try:
        listed = close_stale_runs(database_session, max_age_hours=6, dry_run=True)
        assert [run.id for run in listed if run.id in ids] == [stuck.id]
        database_session.expire_all()
        assert stuck.status == "running"

        closed = close_stale_runs(database_session, max_age_hours=6)
        assert [run.id for run in closed if run.id in ids] == [stuck.id]

        database_session.expire_all()
        assert stuck.status == "failed"
        assert stuck.finished_at is not None
        assert "closed by VEXTRO" in stuck.error_summary
        # A crawl that started recently may still be working.
        assert current.status == "running"
        assert finished.status == "completed"

        # Nothing is left to close the second time.
        again = close_stale_runs(database_session, max_age_hours=6)
        assert [run.id for run in again if run.id in ids] == []
    finally:
        for run in (stuck, current, finished):
            database_session.delete(run)
        database_session.commit()
