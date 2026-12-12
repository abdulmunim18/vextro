from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.scrape_error import ScrapeError
from app.models.scrape_run import ScrapeRun
from app.services.scrape_monitoring_service import (
    ScrapeMonitoringService,
)


RUNS_ENDPOINT = "/api/v1/internal/acquisition/runs"
TEST_INGESTION_KEY = "VextroMonitoringTestKey2026Secure"


@pytest.fixture(autouse=True)
def configure_ingestion_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        settings,
        "ingestion_api_key",
        TEST_INGESTION_KEY,
    )


@pytest.fixture(autouse=True)
def clean_monitoring_records(
    database_session: Session,
) -> Generator[None, None, None]:
    yield
    database_session.rollback()
    database_session.execute(delete(ScrapeError))
    database_session.execute(delete(ScrapeRun))
    database_session.commit()


def headers(key: str = TEST_INGESTION_KEY) -> dict[str, str]:
    return {"X-Ingestion-Key": key}


def start_run(
    client: TestClient,
    *,
    platform: str = "daraz",
    spider_name: str = "daraz_smartphones",
    trigger_type: str = "test",
) -> dict:
    response = client.post(
        RUNS_ENDPOINT,
        headers=headers(),
        json={
            "platform": platform,
            "spider_name": spider_name,
            "trigger_type": trigger_type,
            "parser_version": f"{platform}-v1",
        },
    )
    assert response.status_code == 201
    return response.json()


def finish_run(
    client: TestClient,
    run_id: int,
    *,
    crawl_succeeded: bool,
    discovered: int,
    ingested: int,
    rejected: int,
    failed: int,
    errors: int,
):
    return client.patch(
        f"{RUNS_ENDPOINT}/{run_id}",
        headers=headers(),
        json={
            "crawl_succeeded": crawl_succeeded,
            "items_discovered": discovered,
            "items_ingested": ingested,
            "items_rejected": rejected,
            "items_failed": failed,
            "error_count": errors,
        },
    )


def test_run_lifecycle_finishes_completed(client: TestClient) -> None:
    run = start_run(client)
    assert run["status"] == "running"
    assert run["finished_at"] is None

    response = finish_run(
        client,
        run["id"],
        crawl_succeeded=True,
        discovered=12,
        ingested=12,
        rejected=0,
        failed=0,
        errors=0,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["finished_at"] is not None


def test_a_crawl_that_discovered_nothing_is_not_a_success(
    client: TestClient,
) -> None:
    """An empty marketplace crawl means the catalog page stopped parsing.

    Reporting it as completed hid a PriceOye run that collected zero items
    behind a green status in the operations dashboard.
    """

    run = start_run(client, platform="priceoye", spider_name="priceoye_smartphones")

    response = finish_run(
        client,
        run["id"],
        crawl_succeeded=True,
        discovered=0,
        ingested=0,
        rejected=0,
        failed=0,
        errors=0,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "failed"
    assert "without discovering" in body["error_summary"]


def test_a_new_crawl_closes_the_run_its_predecessor_abandoned(
    client: TestClient,
    database_session: Session,
) -> None:
    """A killed crawl left its run marked running for weeks."""

    abandoned = start_run(client)

    database_session.rollback()
    stale = database_session.get(ScrapeRun, abandoned["id"])
    assert stale is not None
    stale.started_at = datetime.now(UTC) - timedelta(days=13)
    database_session.commit()

    start_run(client)

    database_session.rollback()
    database_session.expire_all()
    closed = database_session.get(ScrapeRun, abandoned["id"])

    assert closed is not None
    assert closed.status == "failed"
    assert closed.finished_at is not None
    assert "without reporting completion" in (closed.error_summary or "")


def test_a_running_crawl_is_left_alone_while_it_is_still_young(
    client: TestClient,
    database_session: Session,
) -> None:
    """Two crawls started minutes apart must not cancel each other."""

    first = start_run(client)
    start_run(client)

    database_session.rollback()
    database_session.expire_all()
    untouched = database_session.get(ScrapeRun, first["id"])

    assert untouched is not None
    assert untouched.status == "running"


def test_partial_run_persists_counters_and_related_errors(
    client: TestClient,
    database_session: Session,
) -> None:
    run = start_run(client)
    run_id = run["id"]

    success = client.post(
        f"{RUNS_ENDPOINT}/{run_id}/items/ingested",
        headers=headers(),
    )
    assert success.status_code == 200

    invalid_price = client.post(
        f"{RUNS_ENDPOINT}/{run_id}/errors",
        headers=headers(),
        json={
            "outcome": "rejected",
            "item_discovered": True,
            "external_listing_id": "daraz-invalid-price",
            "product_url": "https://www.daraz.pk/products/invalid",
            "error_type": "invalid_price",
            "error_stage": "validation",
            "message": "Marketplace price was invalid.",
            "raw_value": "'Call for Price'",
            "metadata": {},
        },
    )
    assert invalid_price.status_code == 201

    delivery_failure = client.post(
        f"{RUNS_ENDPOINT}/{run_id}/errors",
        headers=headers(),
        json={
            "outcome": "failed",
            "item_discovered": True,
            "external_listing_id": "daraz-timeout",
            "product_url": "https://www.daraz.pk/products/timeout",
            "error_type": "backend_timeout",
            "error_stage": "delivery",
            "message": "Secure acquisition timed out.",
            "metadata": {},
        },
    )
    assert delivery_failure.status_code == 201

    response = finish_run(
        client,
        run_id,
        crawl_succeeded=True,
        discovered=3,
        ingested=1,
        rejected=1,
        failed=1,
        errors=2,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "partial"
    assert body["items_discovered"] == 3
    assert body["items_ingested"] == 1
    assert body["items_rejected"] == 1
    assert body["items_failed"] == 1
    assert body["error_count"] == 2

    database_session.expire_all()
    saved_run = database_session.scalar(
        select(ScrapeRun).where(ScrapeRun.id == run_id)
    )
    assert saved_run is not None
    assert saved_run.status == "partial"

    errors = list(
        database_session.scalars(
            select(ScrapeError)
            .where(ScrapeError.scrape_run_id == run_id)
            .order_by(ScrapeError.id)
        ).all()
    )
    assert [error.error_type for error in errors] == [
        "invalid_price",
        "backend_timeout",
    ]


def test_a_product_lookup_that_finds_nothing_has_its_answer(client: TestClient) -> None:
    """Daraz not selling the iPad Pro is a result, not a failed crawl."""

    run = start_run(client, spider_name="daraz_tablets", trigger_type="on_demand")

    response = finish_run(
        client,
        run["id"],
        crawl_succeeded=True,
        discovered=0,
        ingested=0,
        rejected=0,
        failed=0,
        errors=0,
    )

    assert response.status_code == 200
    assert response.json()["status"] == "completed"
    assert "lists nothing" in response.json()["error_summary"]


def test_failed_run_is_represented(client: TestClient) -> None:
    run = start_run(client)
    response = finish_run(
        client,
        run["id"],
        crawl_succeeded=False,
        discovered=0,
        ingested=0,
        rejected=0,
        failed=1,
        errors=1,
    )
    assert response.status_code == 200
    assert response.json()["status"] == "failed"


def test_platform_runs_remain_independent(client: TestClient) -> None:
    daraz = start_run(client)
    priceoye = start_run(
        client,
        platform="priceoye",
        spider_name="priceoye_smartphones",
    )
    assert daraz["id"] != priceoye["id"]
    assert daraz["platform"] == "daraz"
    assert priceoye["platform"] == "priceoye"


@pytest.mark.parametrize("provided_headers", [{}, headers("wrong-key")])
def test_monitoring_routes_require_ingestion_key(
    client: TestClient,
    provided_headers: dict[str, str],
) -> None:
    response = client.post(
        RUNS_ENDPOINT,
        headers=provided_headers,
        json={
            "platform": "daraz",
            "spider_name": "daraz_smartphones",
            "trigger_type": "test",
            "parser_version": "daraz-v1",
        },
    )
    assert response.status_code == 401


def test_monitoring_redacts_sensitive_values(
    client: TestClient,
) -> None:
    run = start_run(client)
    response = client.post(
        f"{RUNS_ENDPOINT}/{run['id']}/errors",
        headers=headers(),
        json={
            "outcome": "failed",
            "item_discovered": False,
            "error_type": "spider_error",
            "error_stage": "parse",
            "message": f"Failure containing {TEST_INGESTION_KEY}",
            "metadata": {
                "authorization": TEST_INGESTION_KEY,
                "attempt": 2,
            },
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert TEST_INGESTION_KEY not in body["message"]
    assert body["error_metadata"]["authorization"] == "[REDACTED]"


def test_run_detail_returns_related_errors(client: TestClient) -> None:
    run = start_run(client)
    client.post(
        f"{RUNS_ENDPOINT}/{run['id']}/errors",
        headers=headers(),
        json={
            "outcome": "rejected",
            "error_type": "invalid_price",
            "error_stage": "validation",
            "message": "Invalid price",
        },
    )

    response = client.get(
        f"{RUNS_ENDPOINT}/{run['id']}",
        headers=headers(),
    )
    assert response.status_code == 200
    assert len(response.json()["errors"]) == 1
    assert response.json()["errors"][0]["error_type"] == "invalid_price"


def test_closing_every_running_row_is_an_option(
    client: TestClient,
    database_session: Session,
) -> None:
    """An operator closing a crawl they killed means every running row.

    ``0`` once fell through to the six-hour default, so the run they had
    just stopped stayed open.
    """

    run = start_run(client)

    database_session.rollback()
    started = database_session.get(ScrapeRun, run["id"])
    assert started is not None
    # A minute of age, so the assertion does not race the clock the cutoff
    # is computed from.
    started.started_at = datetime.now(UTC) - timedelta(minutes=1)
    database_session.commit()

    closed = ScrapeMonitoringService().reconcile_stale_runs(
        database_session,
        max_age_hours=0,
    )
    database_session.commit()

    assert closed >= 1

    database_session.expire_all()
    stored = database_session.get(ScrapeRun, run["id"])

    assert stored is not None
    assert stored.status == "failed"


def test_layout_change_note_needs_a_baseline_and_ignores_rate_limits() -> None:
    from app.services.scrape_monitoring_service import layout_change_note

    assert layout_change_note(20, [300, 310], None) is None
    assert layout_change_note(200, [300, 310, 290], None) is None
    assert layout_change_note(20, [300, 310, 290], "rate_limited: 4") is None
    note = layout_change_note(20, [300, 310, 290], None)
    assert note is not None and "found 20 items, usually about 300" in note


def test_a_full_crawl_with_a_sharp_drop_is_flagged_as_a_layout_change(
    client: TestClient,
) -> None:
    spider = "shophive_layout_test"
    for _ in range(3):
        run = start_run(client, platform="shophive", spider_name=spider, trigger_type="manual")
        assert finish_run(
            client, run["id"], crawl_succeeded=True, discovered=300,
            ingested=300, rejected=0, failed=0, errors=0,
        ).json()["status"] == "completed"

    run = start_run(client, platform="shophive", spider_name=spider, trigger_type="manual")
    response = client.patch(
        f"{RUNS_ENDPOINT}/{run['id']}",
        headers=headers(),
        json={
            "crawl_succeeded": True,
            "full_crawl": True,
            "items_discovered": 12,
            "items_ingested": 12,
            "items_rejected": 0,
            "items_failed": 0,
            "error_count": 0,
        },
    )
    body = response.json()
    assert body["status"] == "partial"
    assert "Possible layout change: found 12 items, usually about 300" in body["error_summary"]


def test_finished_run_keeps_proxy_numbers_without_passwords(client: TestClient) -> None:
    run = start_run(client)
    proxy = {
        "id": "p1",
        "proxy": "http://user:s3cret@10.0.0.1:8080",
        "state": "healthy",
        "requests": 5,
        "successes": 4,
        "failures": 0,
        "blocks": 1,
        "avg_latency_ms": 1200,
        "blocked_stores": ["priceoye.pk"],
    }
    response = client.patch(
        f"{RUNS_ENDPOINT}/{run['id']}",
        headers=headers(),
        json={
            "crawl_succeeded": True,
            "items_discovered": 3,
            "items_ingested": 3,
            "items_rejected": 0,
            "items_failed": 0,
            "error_count": 0,
            "proxy_stats": [proxy],
        },
    )
    assert response.status_code == 200
    stored = response.json()["proxy_stats"]
    assert stored[0]["proxy"] == "http://user:***@10.0.0.1:8080"
    assert "s3cret" not in response.text
    assert stored[0]["blocks"] == 1

    bad = start_run(client)
    response = client.patch(
        f"{RUNS_ENDPOINT}/{bad['id']}",
        headers=headers(),
        json={
            "crawl_succeeded": True,
            "items_discovered": 1,
            "items_ingested": 1,
            "items_rejected": 0,
            "items_failed": 0,
            "error_count": 0,
            "proxy_stats": [{**proxy, "requests": -1}],
        },
    )
    assert response.status_code == 422


def test_run_without_proxies_has_no_proxy_numbers(client: TestClient) -> None:
    run = start_run(client)
    response = finish_run(
        client, run["id"], crawl_succeeded=True, discovered=1, ingested=1, rejected=0, failed=0, errors=0
    )
    assert response.json()["proxy_stats"] is None
