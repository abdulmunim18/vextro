"""Tests for the crawl scheduler's startup, interval and single-instance rules."""

from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread, Timer

import pytest

from vextro_scraper import scheduler
from vextro_scraper.single_instance import (
    SchedulerAlreadyRunningError,
    SingleInstanceLock,
)


@pytest.fixture(autouse=True)
def clear_scheduler_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Start each test from the documented defaults."""

    for name in (
        "SCRAPER_ENABLED",
        "SCRAPER_RUN_ON_STARTUP",
        "SCRAPER_INTERVAL_HOURS",
        "SCRAPER_SPIDERS",
        "SCRAPER_LOCK_PATH",
    ):
        monkeypatch.delenv(name, raising=False)


# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------


def test_defaults_match_the_documented_behaviour():
    """Enabled, crawl on startup, then every twelve hours: all three
    marketplaces, then the guide site that looks up what they listed."""

    assert scheduler._environment_flag("SCRAPER_ENABLED", default=True) is True
    assert (
        scheduler._environment_flag("SCRAPER_RUN_ON_STARTUP", default=True)
        is True
    )
    assert scheduler._interval_hours() == 12.0
    assert scheduler._configured_spiders() == (
        "priceoye_smartphones",
        "daraz_smartphones",
        "shophive_smartphones",
        "priceoye_tablets",
        "shophive_tablets",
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
        "whatmobile_opinions",
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("true", True),
        ("True", True),
        ("1", True),
        ("yes", True),
        ("on", True),
        ("false", False),
        ("0", False),
        ("no", False),
        ("", True),
    ],
)
def test_flags_read_every_reasonable_spelling(
    monkeypatch: pytest.MonkeyPatch,
    raw: str,
    expected: bool,
) -> None:
    monkeypatch.setenv("SCRAPER_ENABLED", raw)

    assert (
        scheduler._environment_flag("SCRAPER_ENABLED", default=True)
        is expected
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("6", 6.0), ("0.5", 0.5), ("12", 12.0), ("0", 12.0), ("-3", 12.0),
     ("not-a-number", 12.0)],
)
def test_interval_rejects_values_that_would_crawl_continuously(
    monkeypatch: pytest.MonkeyPatch,
    raw: str,
    expected: float,
) -> None:
    monkeypatch.setenv("SCRAPER_INTERVAL_HOURS", raw)

    assert scheduler._interval_hours() == expected


def test_spider_list_is_configurable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SCRAPER_SPIDERS", " daraz_smartphones , , ")

    assert scheduler._configured_spiders() == ("daraz_smartphones",)


# --------------------------------------------------------------------------
# Startup run and the twelve-hour interval
# --------------------------------------------------------------------------


def test_startup_run_is_scheduled_immediately_then_every_interval():
    """One run now, the next one twelve hours later."""

    # The scheduler is configured but never started, so nothing crawls here.
    job = scheduler.build_scheduler(
        run_on_startup=True,
        interval_hours=12,
    ).get_job(scheduler.JOB_ID)

    assert job is not None
    assert job.next_run_time <= datetime.now(job.next_run_time.tzinfo)
    assert job.trigger.interval == timedelta(hours=12)
    assert job.max_instances == 1
    assert job.coalesce is True


def test_without_a_startup_run_the_first_crawl_waits_one_interval():
    job = scheduler.build_scheduler(
        run_on_startup=False,
        interval_hours=12,
    ).get_job(scheduler.JOB_ID)
    now = datetime.now(job.next_run_time.tzinfo)

    assert job.next_run_time > now + timedelta(hours=11)


def test_disabled_scheduler_never_takes_the_lock(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    """SCRAPER_ENABLED=false exits before scheduling or locking anything."""

    lock_path = tmp_path / "scheduler.lock"
    monkeypatch.setenv("SCRAPER_ENABLED", "false")
    monkeypatch.setenv("SCRAPER_LOCK_PATH", str(lock_path))

    assert scheduler.main() == 0
    assert not lock_path.exists()


# --------------------------------------------------------------------------
# Part 16 - duplicate schedulers and overlapping crawls
# --------------------------------------------------------------------------


def test_a_second_scheduler_process_cannot_take_the_lock(tmp_path) -> None:
    """Two schedulers would mean two overlapping twelve-hour crawls."""

    lock_path = tmp_path / "scheduler.lock"
    first = SingleInstanceLock(lock_path)
    first.acquire()

    try:
        with pytest.raises(SchedulerAlreadyRunningError):
            SingleInstanceLock(lock_path).acquire()
    finally:
        first.release()

    # Releasing hands the lock to the next process cleanly.
    second = SingleInstanceLock(lock_path)
    second.acquire()
    second.release()


def test_main_exits_quietly_when_another_scheduler_holds_the_lock(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    """A duplicate launch is a no-op, not a crash and not a second crawler."""

    lock_path = tmp_path / "scheduler.lock"
    monkeypatch.setenv("SCRAPER_LOCK_PATH", str(lock_path))

    started: list[bool] = []
    monkeypatch.setattr(
        scheduler,
        "build_scheduler",
        lambda **_: started.append(True),
    )

    holder = SingleInstanceLock(lock_path)
    holder.acquire()

    try:
        assert scheduler.main() == 0
        assert started == []
    finally:
        holder.release()


def test_an_overrunning_crawl_is_skipped_not_doubled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A crawl still running when the next one fires does not stack up."""

    monkeypatch.setenv("SCRAPER_SPIDERS", "daraz_smartphones")

    attempts: list[bool] = []

    def fake_run(*_args, **_kwargs):
        # Re-entering while the first crawl holds the lock must be refused.
        attempts.append(scheduler.trigger_spiders())

        class _Completed:
            stderr = ""

        return _Completed()

    monkeypatch.setattr(scheduler, "_run_spider", fake_run)

    assert scheduler.trigger_spiders() is True
    assert attempts == [False]


def test_a_failing_spider_does_not_stop_the_other_platform(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One marketplace being down must not cancel the other's refresh."""

    monkeypatch.setenv(
        "SCRAPER_SPIDERS",
        "priceoye_smartphones,daraz_smartphones",
    )

    attempted: list[str] = []

    def fake_run(command, **_kwargs):
        spider = command
        attempted.append(spider)

        if spider == "priceoye_smartphones":
            raise OSError("marketplace unreachable")

        class _Completed:
            stderr = ""

        return _Completed()

    monkeypatch.setattr(scheduler, "_run_spider", fake_run)

    assert scheduler.trigger_spiders() is True
    assert attempted == ["priceoye_smartphones", "daraz_smartphones"]


def test_timeout_continues_to_next_spider(monkeypatch):
    attempted = []

    def run(spider):
        attempted.append(spider)
        if spider == "first":
            raise scheduler.subprocess.TimeoutExpired(spider, 60)

    monkeypatch.setattr(scheduler, "_run_spider", run)
    assert scheduler.trigger_spiders(("first", "second")) is True
    assert attempted == ["first", "second"]


def test_subprocess_streams_output_and_has_deadline(monkeypatch):
    calls = {}

    class Process:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def wait(self, timeout=None):
            calls["timeout"] = timeout
            return 0

    def popen(command, **kwargs):
        calls.update(kwargs)
        return Process()

    monkeypatch.setenv("SCRAPER_SPIDER_TIMEOUT_SECONDS", "120")
    monkeypatch.setattr(scheduler.subprocess, "Popen", popen)
    scheduler._run_spider("example")
    assert calls["timeout"] == 120
    assert "stdout" not in calls and "stderr" not in calls


def test_windows_timeout_terminates_child_tree(monkeypatch):
    calls = []

    class Process:
        pid = 12345

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def wait(self, timeout=None):
            if timeout is not None:
                raise scheduler.subprocess.TimeoutExpired("scrapy", timeout)
            calls.append("reaped")
            return 1

    monkeypatch.setattr(scheduler.os, "name", "nt")
    monkeypatch.setattr(scheduler.subprocess, "Popen", lambda *a, **k: Process())
    monkeypatch.setattr(scheduler.subprocess, "run", lambda cmd, **k: calls.append(cmd))
    with pytest.raises(scheduler.subprocess.TimeoutExpired):
        scheduler._run_spider("example")
    assert calls == [["taskkill", "/PID", "12345", "/T", "/F"], "reaped"]


# --------------------------------------------------------------------------
# Keeping the twelve-hour cycle across restarts, sleep and API downtime
# --------------------------------------------------------------------------


@pytest.fixture
def crawl_cycle(monkeypatch: pytest.MonkeyPatch, tmp_path):
    """Control the clock, the API and the spiders. Nothing really crawls."""

    class Cycle:
        now = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)
        api_ready = True
        ran: list[str] = []
        spider_hours = 0

        def run_spider(self, spider: str) -> None:
            self.ran.append(spider)
            self.now += timedelta(hours=self.spider_hours)

        def first_run(self, run_on_startup: bool = True) -> datetime:
            return scheduler.first_run_time(
                run_on_startup=run_on_startup,
                interval_hours=12,
            )

    cycle = Cycle()
    cycle.ran = []
    monkeypatch.setenv(
        "SCRAPER_LOCK_PATH",
        str(tmp_path / "scraper-scheduler.lock"),
    )
    monkeypatch.setenv("SCRAPER_SPIDERS", "first,second,third")
    monkeypatch.setattr(scheduler, "_now", lambda: cycle.now)
    monkeypatch.setattr(scheduler, "_api_is_ready", lambda: cycle.api_ready)
    monkeypatch.setattr(scheduler, "_run_spider", cycle.run_spider)

    return cycle


def test_a_restart_keeps_the_twelve_hour_cycle(crawl_cycle) -> None:
    """A restart soon after a full crawl must not crawl everything again."""

    started_at = crawl_cycle.now
    assert crawl_cycle.first_run() == started_at

    crawl_cycle.spider_hours = 1
    due_at = started_at + timedelta(hours=12)
    assert scheduler.run_scheduled_crawl() == due_at
    assert crawl_cycle.ran == ["first", "second", "third"]

    # It is now three hours after the start.
    assert crawl_cycle.first_run() == due_at
    assert crawl_cycle.first_run(run_on_startup=False) == due_at

    # The computer was off when the next crawl was due.
    crawl_cycle.now = started_at + timedelta(days=2)
    assert crawl_cycle.first_run() == crawl_cycle.now
    assert crawl_cycle.first_run(
        run_on_startup=False,
    ) == crawl_cycle.now + timedelta(hours=12)

    scheduler.run_scheduled_crawl()
    assert crawl_cycle.ran == ["first", "second", "third"] * 2


def test_an_interrupted_crawl_continues_where_it_stopped(
    crawl_cycle,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started_at = crawl_cycle.now

    def shut_down(spider: str) -> None:
        if spider == "second":
            raise KeyboardInterrupt
        crawl_cycle.run_spider(spider)

    monkeypatch.setattr(scheduler, "_run_spider", shut_down)
    with pytest.raises(KeyboardInterrupt):
        scheduler.run_scheduled_crawl()

    monkeypatch.setattr(scheduler, "_run_spider", crawl_cycle.run_spider)
    crawl_cycle.now += timedelta(hours=1)
    assert crawl_cycle.first_run() == crawl_cycle.now
    assert scheduler.run_scheduled_crawl() == started_at + timedelta(hours=12)
    assert crawl_cycle.ran == ["first", "second", "third"]


def test_an_old_interrupted_crawl_starts_again(crawl_cycle) -> None:
    """After a full interval, the prices already collected are old too."""

    scheduler._save_crawl(
        {**scheduler._new_crawl(), "finished_spiders": ["first"]},
    )
    crawl_cycle.now += timedelta(hours=12)

    scheduler.run_scheduled_crawl()
    assert crawl_cycle.ran == ["first", "second", "third"]


def test_a_crawl_waits_for_the_api_and_its_database(crawl_cycle) -> None:
    """Crawling while nothing can be saved would waste the whole cycle."""

    crawl_cycle.api_ready = False
    retry_at = crawl_cycle.now + scheduler.RETRY_DELAY
    assert scheduler.run_scheduled_crawl() == retry_at
    assert crawl_cycle.ran == []
    assert scheduler._read_crawl() is None


def test_a_crawl_stops_when_the_api_goes_down_and_continues_later(
    crawl_cycle,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def run_spider(spider: str) -> None:
        crawl_cycle.run_spider(spider)
        crawl_cycle.api_ready = spider != "first"

    monkeypatch.setattr(scheduler, "_run_spider", run_spider)
    started_at = crawl_cycle.now

    retry_at = started_at + scheduler.RETRY_DELAY
    assert scheduler.run_scheduled_crawl() == retry_at
    assert crawl_cycle.ran == ["first"]

    crawl_cycle.api_ready = True
    crawl_cycle.now = retry_at
    assert scheduler.run_scheduled_crawl() == started_at + timedelta(hours=12)
    assert crawl_cycle.ran == ["first", "second", "third"]


def test_a_failed_spider_is_not_repeated_until_the_next_cycle(
    crawl_cycle,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(spider: str) -> None:
        crawl_cycle.run_spider(spider)
        raise OSError("store unreachable")

    monkeypatch.setattr(scheduler, "_run_spider", fail)
    due_at = crawl_cycle.now + timedelta(hours=12)

    assert scheduler.run_scheduled_crawl() == due_at
    assert crawl_cycle.first_run() == due_at


def test_a_crawl_longer_than_the_interval_waits_for_the_next_slot(
    crawl_cycle,
) -> None:
    crawl_cycle.spider_hours = 5
    started_at = crawl_cycle.now

    assert scheduler.run_scheduled_crawl() == started_at + timedelta(hours=24)


@pytest.mark.parametrize(
    "content",
    [
        "",
        "not json",
        "[]",
        "{}",
        '{"started_at": 5, "finished_spiders": []}',
        '{"started_at": "2026-12-01T08:00:00", "finished_spiders": []}',
        '{"started_at": "2026-12-01T07:00:00+00:00"}',
        # A clock that was wrong once must not stop crawls for years.
        '{"started_at": "2099-01-01T00:00:00+00:00",'
        ' "finished_spiders": ["first", "second", "third"]}',
    ],
)
def test_an_unusable_record_means_a_crawl_is_due(crawl_cycle, content) -> None:
    scheduler._record_path().write_text(content, encoding="utf-8")

    assert scheduler._read_crawl() is None
    assert crawl_cycle.first_run() == crawl_cycle.now


@pytest.mark.parametrize("trigger", [None, "manual"])
def test_scheduled_crawls_are_labelled_scheduler(
    crawl_cycle,
    monkeypatch: pytest.MonkeyPatch,
    trigger: str | None,
) -> None:
    """The documented command used to save its crawls as manual ones."""

    # Setting it first makes pytest restore it after the test.
    monkeypatch.setenv("VEXTRO_SCRAPE_TRIGGER", trigger or "")
    monkeypatch.setenv("VEXTRO_SCRAPE_LOG_LEVEL", "WARNING")
    if trigger is None:
        monkeypatch.delenv("VEXTRO_SCRAPE_TRIGGER")

    labels = []

    def build(**options):
        assert options["first_run"] == crawl_cycle.now
        real = scheduler_builder(**options)
        real.start = lambda: labels.append(
            scheduler.os.environ["VEXTRO_SCRAPE_TRIGGER"],
        )
        return real

    scheduler_builder = scheduler.build_scheduler
    monkeypatch.setattr(scheduler, "build_scheduler", build)
    monkeypatch.setattr(scheduler.sys, "argv", ["scheduler"])

    assert scheduler.main() == 0
    assert labels == ["scheduler"]


def test_a_full_manual_run_counts_but_a_partial_one_does_not(
    crawl_cycle,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(scheduler.sys, "argv", ["scheduler", "--once"])
    monkeypatch.setenv("VEXTRO_SCRAPE_TRIGGER", "manual")
    monkeypatch.setattr(
        scheduler,
        "DEFAULT_SPIDERS",
        ("first", "second", "third"),
    )
    started_at = crawl_cycle.now

    assert scheduler.main() == 0
    assert scheduler.os.environ["VEXTRO_SCRAPE_TRIGGER"] == "manual"
    assert crawl_cycle.first_run() == started_at + timedelta(hours=12)

    crawl_cycle.now += timedelta(hours=1)
    monkeypatch.setenv("SCRAPER_SPIDERS", "second")
    assert scheduler.main() == 0
    assert crawl_cycle.ran == ["first", "second", "third", "second"]

    monkeypatch.setenv("SCRAPER_SPIDERS", "first,second,third")
    assert crawl_cycle.first_run() == started_at + timedelta(hours=12)


def test_a_late_crawl_still_runs_and_the_clock_is_checked_often() -> None:
    """Sleep must delay a crawl by minutes, not skip it for twelve hours."""

    built = scheduler.build_scheduler(run_on_startup=True, interval_hours=12)

    assert built.get_job(scheduler.JOB_ID).misfire_grace_time is None
    clock_job = built.get_job(scheduler.CLOCK_JOB_ID)
    assert clock_job.misfire_grace_time is None
    assert clock_job.trigger.interval <= timedelta(minutes=5)


def test_the_running_scheduler_uses_the_time_each_crawl_returns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A real scheduler repeats a crawl when told to, then waits."""

    runs = []

    def crawl() -> datetime:
        runs.append(datetime.now(timezone.utc))
        if len(runs) < 3:
            return runs[-1] + timedelta(milliseconds=100)
        Timer(0.5, lambda: built.shutdown(wait=False)).start()
        return runs[-1] + timedelta(hours=12)

    monkeypatch.setattr(scheduler, "run_scheduled_crawl", crawl)
    built = scheduler.build_scheduler(run_on_startup=True, interval_hours=12)
    stop_anyway = Timer(20, lambda: built.shutdown(wait=False))
    stop_anyway.start()
    built.start()
    stop_anyway.cancel()

    assert len(runs) == 3


def test_the_api_check_reads_the_database_health(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The plain /health page is fine even when PostgreSQL is stopped."""

    asked = []

    class Handler(BaseHTTPRequestHandler):
        status = 200

        def do_GET(self) -> None:
            asked.append(self.path)
            self.send_response(type(self).status)
            self.end_headers()

        def log_message(self, *_args) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv(
        "VEXTRO_API_URL",
        f"http://127.0.0.1:{server.server_port}/",
    )

    try:
        assert scheduler._api_is_ready() is True
        Handler.status = 503
        assert scheduler._api_is_ready() is False
    finally:
        server.shutdown()
        server.server_close()

    assert scheduler._api_is_ready() is False
    assert asked == ["/database/health"] * 2
