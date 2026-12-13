"""The VEXTRO smartphone crawl scheduler.

Behaviour, all of it configurable through the environment:

* ``SCRAPER_ENABLED`` (default ``true``) - run at all.
* ``SCRAPER_RUN_ON_STARTUP`` (default ``true``) - crawl when the scheduler
  process starts if a crawl is due, then fall into the interval.
* ``SCRAPER_INTERVAL_HOURS`` (default ``12``) - how long between crawls.
* ``SCRAPER_SPIDERS`` - comma-separated spider names to run, in order.
* ``SCRAPER_LOCK_PATH`` - where the single-instance lock lives.

The scheduler is a dedicated process: spiders run as subprocesses, so a long
crawl can never block FastAPI request handling. Only one scheduler may exist
at a time, enforced by an operating-system lock rather than by convention,
and APScheduler is configured so a crawl that overruns its window is never
joined by a second one.

Each crawl is recorded next to the lock file. After a restart, the interval
therefore counts from the last crawl, and an interrupted crawl continues with
the spiders it had not finished. A crawl waits while the API or its database
is down, because nothing it collected could be saved.

Run it with::

    python -m vextro_scraper.scheduler
"""

from __future__ import annotations

import http.client
import json
import os
import subprocess
import sys
import threading
import urllib.request
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

from apscheduler.schedulers.blocking import BlockingScheduler

from vextro_scraper.local_env import load_local_env
from vextro_scraper.single_instance import (
    SchedulerAlreadyRunningError,
    SingleInstanceLock,
)


SCRAPER_PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = SCRAPER_PROJECT_ROOT.parent

DEFAULT_SPIDERS = (
    "priceoye_smartphones",
    "daraz_smartphones",
    "shophive_smartphones",
    "priceoye_tablets",
    "shophive_tablets",
    # After the two above: its listings only join tablets they catalogued.
    "daraz_tablets",
    "priceoye_smartwatches",
    "shophive_smartwatches",
    "daraz_smartwatches",
    "priceoye_audio",
    "shophive_audio",
    "daraz_audio",
    "priceoye_laptops",
    "shophive_laptops",
    "daraz_laptops",
    "friendshome_acs",
    "jalal_acs",
    "priceoye_acs",
    # Marketplaces whose sellers write their own titles, after the stores
    # that catalogue the ACs they join.
    "telemart_acs",
    "daraz_acs",
    "friendshome_tvs",
    "jalal_tvs",
    "priceoye_tvs",
    "shophive_tvs",
    "telemart_tvs",
    "daraz_tvs",
    "friendshome_fridges",
    "jalal_fridges",
    "priceoye_fridges",
    "telemart_fridges",
    "daraz_fridges",
    "daraz_freezers",
    "friendshome_washers",
    "jalal_washers",
    "telemart_washers",
    "daraz_washers",
    "friendshome_microwaves",
    "jalal_microwaves",
    "telemart_microwaves",
    "daraz_microwaves",
    # Last: it looks up the phones the marketplace crawls just listed.
    "whatmobile_opinions",
)
JOB_ID = "vextro-marketplace-refresh"
CLOCK_JOB_ID = "vextro-clock-check"

# How long to wait before trying again when the API is not available, and
# how often to read the clock again.
RETRY_DELAY = timedelta(minutes=5)

# One crawl at a time, process-wide. The OS lock keeps other processes out;
# this keeps a manually triggered run from overlapping a scheduled one.
_crawl_lock = threading.Lock()


def _environment_flag(name: str, *, default: bool) -> bool:
    """Read a boolean environment flag."""

    raw_value = os.getenv(name)

    if raw_value is None or not raw_value.strip():
        return default

    return raw_value.strip().lower() in {"1", "true", "yes", "on"}


def _interval_hours() -> float:
    """Read the configured crawl interval, falling back to twelve hours."""

    raw_value = os.getenv("SCRAPER_INTERVAL_HOURS", "12")

    try:
        hours = float(raw_value)
    except (TypeError, ValueError):
        hours = 12.0

    # A non-positive interval would make APScheduler crawl continuously.
    return hours if hours > 0 else 12.0


def _configured_spiders() -> tuple[str, ...]:
    """Read the spiders to run, in order."""

    raw_value = os.getenv("SCRAPER_SPIDERS")

    if not raw_value or not raw_value.strip():
        return DEFAULT_SPIDERS

    spiders = tuple(
        name.strip()
        for name in raw_value.split(",")
        if name.strip()
    )

    return spiders or DEFAULT_SPIDERS


def _lock_path() -> Path:
    """Return where the single-instance lock file lives."""

    configured = os.getenv("SCRAPER_LOCK_PATH")

    if configured and configured.strip():
        return Path(configured.strip())

    return REPOSITORY_ROOT / ".runtime" / "scraper-scheduler.lock"


def _record_path() -> Path:
    """Return where the last crawl is recorded."""

    return _lock_path().with_name("scraper-schedule.json")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _new_crawl() -> dict:
    return {"started_at": _now().isoformat(), "finished_spiders": []}


def _started_at(crawl: dict) -> datetime:
    return datetime.fromisoformat(crawl["started_at"])


def _read_crawl() -> dict | None:
    """Return the last recorded crawl, or ``None`` without a usable record."""

    try:
        crawl = json.loads(_record_path().read_text(encoding="utf-8"))
        is_usable = (
            _started_at(crawl) <= _now()
            and isinstance(crawl["finished_spiders"], list)
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None

    return crawl if is_usable else None


def _save_crawl(crawl: dict) -> None:
    """Replace the record in one step, so a crash cannot leave half a file."""

    path = _record_path()
    temporary_path = path.with_suffix(".tmp")

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path.write_text(json.dumps(crawl), encoding="utf-8")
        os.replace(temporary_path, path)
    except OSError as error:
        _log(f"The crawl could not be recorded: {error}")


def _remaining_spiders(crawl: dict) -> tuple[str, ...]:
    """Return the configured spiders this crawl has not finished."""

    return tuple(
        spider
        for spider in _configured_spiders()
        if spider not in crawl["finished_spiders"]
    )


def _api_is_ready() -> bool:
    """Return whether the API and its database can save crawled listings."""

    base_url = os.getenv("VEXTRO_API_URL") or "http://127.0.0.1:8000"

    try:
        with urllib.request.urlopen(
            f"{base_url.rstrip('/')}/database/health",
            timeout=15,
        ) as response:
            return response.status == 200
    except (OSError, ValueError, http.client.HTTPException):
        return False


def _log(message: str) -> None:
    print(f"[SCHEDULER] {message}", flush=True)


def _check_proxies() -> None:
    """Log which proxies work before crawling; never stops the scheduler."""

    if not _environment_flag("PROXY_ENABLED", default=False):
        return
    from vextro_scraper import proxy_check

    try:
        rows = proxy_check.check_pool(proxy_check.project_settings())
    except Exception as error:  # a bad list must still be visible in the log
        _log(f"Proxy check failed: {error}")
        return
    for line in proxy_check.format_table(rows).splitlines():
        _log(f"Proxy check: {line}")
    if not any(row["ok"] for row in rows):
        _log("No proxy works; store requests will fail until one does.")


def _run_spider(spider: str) -> None:
    """Stream output and bound runtime, including Windows launcher children."""
    timeout = int(os.getenv("SCRAPER_SPIDER_TIMEOUT_SECONDS", "14400"))
    if timeout < 60:
        raise ValueError("SCRAPER_SPIDER_TIMEOUT_SECONDS must be at least 60")
    command = [sys.executable, "-u", "-m", "scrapy", "crawl", spider]
    with subprocess.Popen(command, cwd=SCRAPER_PROJECT_ROOT) as process:
        try:
            code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    capture_output=True, check=False,
                )
            else:
                process.kill()
            process.wait()
            raise
        if code:
            raise subprocess.CalledProcessError(code, command)


def trigger_spiders(
    spiders: tuple[str, ...] | None = None,
    *,
    can_continue: Callable[[], bool] | None = None,
    on_finished: Callable[[str], None] | None = None,
) -> bool:
    """Run every configured spider once, sequentially.

    Returns ``False`` when another crawl is still running, so an overrunning
    crawl is skipped rather than doubled up. It also returns ``False`` when
    ``can_continue`` stops the crawl before its last spider.
    """

    if not _crawl_lock.acquire(blocking=False):
        _log(
            "Skipped this run because the previous crawl is still in "
            "progress."
        )
        return False

    try:
        started_at = datetime.now()
        _log(
            "Starting automated run at "
            f"{started_at.strftime('%Y-%m-%d %H:%M:%S')}."
        )

        for spider in spiders or _configured_spiders():
            if can_continue is not None and not can_continue():
                _log(
                    "The VEXTRO API or its database is not available. "
                    f"The crawl stopped before {spider}."
                )
                return False

            _log(f"Triggering spider: {spider}")

            try:
                _run_spider(spider)
                _log(f"Crawl completed successfully for {spider}.")
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as error:
                error_output = getattr(error, "stderr", None) or str(error)
                _log(
                    f"Crawl failed for {spider} with error:\n{error_output}"
                )

            if on_finished is not None:
                on_finished(spider)

        _log(
            "Run finished after "
            f"{(datetime.now() - started_at).total_seconds():.0f}s."
        )
        return True
    finally:
        _crawl_lock.release()


def _run_recorded_crawl(
    crawl: dict,
    *,
    can_continue: Callable[[], bool] | None = None,
) -> bool:
    """Run the spiders a crawl still needs, recording each one that ends."""

    spiders = _remaining_spiders(crawl)

    if not spiders:
        return True

    def record(spider: str) -> None:
        crawl["finished_spiders"].append(spider)
        _save_crawl(crawl)

    _save_crawl(crawl)

    return trigger_spiders(
        spiders,
        can_continue=can_continue,
        on_finished=record,
    )


def run_scheduled_crawl() -> datetime:
    """Start a crawl, or continue an interrupted one.

    Returns when to run next: soon if the crawl could not finish, otherwise
    one interval after this crawl started. Slots missed by a long crawl are
    skipped.
    """

    interval = timedelta(hours=_interval_hours())

    if not _api_is_ready():
        _log("Waiting: the VEXTRO API or its database is not available.")
        return _now() + RETRY_DELAY

    crawl = _read_crawl()

    if crawl is None or _now() - _started_at(crawl) >= interval:
        crawl = _new_crawl()
    elif crawl["finished_spiders"]:
        _log("Continuing the crawl that was interrupted.")

    if not _run_recorded_crawl(crawl, can_continue=_api_is_ready):
        return _now() + RETRY_DELAY

    next_run = _started_at(crawl) + interval

    while next_run <= _now():
        next_run += interval

    return next_run


def first_run_time(
    *,
    run_on_startup: bool,
    interval_hours: float,
) -> datetime:
    """Return when a scheduler that starts now should first crawl."""

    interval = timedelta(hours=interval_hours)
    crawl = _read_crawl()

    if crawl is not None and not _remaining_spiders(crawl):
        due_at = _started_at(crawl) + interval

        if due_at > _now():
            return due_at

    return _now() if run_on_startup else _now() + interval


def build_scheduler(
    *,
    run_on_startup: bool,
    interval_hours: float,
    first_run: datetime | None = None,
) -> BlockingScheduler:
    """Return a scheduler configured for the smartphone refresh cycle."""

    scheduler = BlockingScheduler()

    def refresh() -> None:
        next_run = run_scheduled_crawl()
        scheduler.modify_job(JOB_ID, next_run_time=next_run)
        _log(f"Next run: {next_run.astimezone():%Y-%m-%d %H:%M:%S}.")

    # Windows does not count sleep in a timed wait. This job does nothing,
    # but each time it runs, the scheduler reads the clock again. A crawl
    # that came due during sleep then starts within minutes of waking.
    scheduler.add_job(
        lambda: None,
        "interval",
        seconds=RETRY_DELAY.total_seconds(),
        id=CLOCK_JOB_ID,
        coalesce=True,
        misfire_grace_time=None,
    )

    scheduler.add_job(
        refresh,
        "interval",
        hours=interval_hours,
        id=JOB_ID,
        # ``max_instances`` plus ``coalesce`` mean a crawl that outlives its
        # window is never joined or queued up behind itself.
        max_instances=1,
        coalesce=True,
        # However late it is, for example after sleep, a due crawl still runs.
        misfire_grace_time=None,
        replace_existing=True,
        next_run_time=first_run or (
            datetime.now()
            if run_on_startup
            else datetime.now() + timedelta(hours=interval_hours)
        ),
    )

    return scheduler


def main() -> int:
    """Start the scheduler process, enforcing a single instance."""

    # The spiders it starts inherit these, including the proxy settings.
    load_local_env()

    if not _environment_flag("SCRAPER_ENABLED", default=True):
        _log("SCRAPER_ENABLED is false; the scheduler will not start.")
        return 0

    run_on_startup = _environment_flag(
        "SCRAPER_RUN_ON_STARTUP",
        default=True,
    )
    interval_hours = _interval_hours()
    lock = SingleInstanceLock(_lock_path())

    try:
        lock.acquire()
    except SchedulerAlreadyRunningError as error:
        _log(str(error))
        return 0

    try:
        _check_proxies()
        if "--once" in sys.argv:
            # A full manual run counts as a refresh. A partial one must not
            # replace the record of the last full crawl.
            if set(DEFAULT_SPIDERS) <= set(_configured_spiders()):
                return 0 if _run_recorded_crawl(_new_crawl()) else 1
            return 0 if trigger_spiders() else 1

        # The spiders inherit these. Without the first one, the API saves
        # scheduled crawls as manual ones.
        os.environ["VEXTRO_SCRAPE_TRIGGER"] = "scheduler"
        os.environ.setdefault("VEXTRO_SCRAPE_LOG_LEVEL", "INFO")

        scheduler = build_scheduler(
            run_on_startup=run_on_startup,
            interval_hours=interval_hours,
            first_run=first_run_time(
                run_on_startup=run_on_startup,
                interval_hours=interval_hours,
            ),
        )
        next_run = scheduler.get_job(JOB_ID).next_run_time

        _log(
            "VEXTRO crawler scheduler is running "
            f"(run_on_startup={run_on_startup}, "
            f"interval_hours={interval_hours:g}, "
            f"spiders={', '.join(_configured_spiders())}). "
            f"Next run: {next_run.astimezone():%Y-%m-%d %H:%M:%S}."
        )

        try:
            scheduler.start()
        except (KeyboardInterrupt, SystemExit):
            _log("Scheduler stopped gracefully.")
    finally:
        lock.release()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
