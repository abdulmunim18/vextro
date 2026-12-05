from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password
from app.main import app
from app.models.role import Role
from app.models.scrape_run import ScrapeRun
from app.models.user import User

client = TestClient(app)

ROUTES = [
    ("GET", "/api/v1/warehouse/metrics", None),
    ("GET", "/api/v1/warehouse/scrape-runs", None),
    (
        "POST",
        "/api/v1/warehouse/scrape-runs/start",
        {"platform": "Daraz", "triggered_by": "MANUAL"},
    ),
    (
        "POST",
        "/api/v1/warehouse/scrape-runs/1/finish",
        {"status": "SUCCESS"},
    ),
    ("POST", "/api/v1/warehouse/maintenance/audit", None),
]


def headers_for(database_session: Session, role_name: str) -> dict[str, str]:
    """Create a user with one role and return their access token header."""

    user = User(
        full_name=f"Warehouse {role_name}",
        email=f"warehouse-{role_name}-{uuid4().hex}@example.com",
        password_hash=hash_password("StrongPassword123!"),
        is_active=True,
        is_verified=True,
    )
    user.roles.append(
        database_session.scalars(
            select(Role).where(Role.name == role_name)
        ).one()
    )
    database_session.add(user)
    database_session.commit()
    token, _ = create_access_token(user_id=user.id, roles=[role_name])

    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def admin(database_session: Session) -> dict[str, str]:
    return headers_for(database_session, "admin")


@pytest.mark.parametrize(
    ("role_name", "expected_status"),
    [(None, 401), ("consumer", 403), ("sme", 403)],
)
def test_only_an_administrator_can_use_the_warehouse(
    database_session: Session,
    role_name: str | None,
    expected_status: int,
) -> None:
    """Anyone could once read these figures and start or finish runs."""

    headers = headers_for(database_session, role_name) if role_name else {}
    count_runs = select(func.count(ScrapeRun.id))
    before = database_session.scalar(count_runs)

    for method, path, body in ROUTES:
        response = client.request(method, path, headers=headers, json=body)
        assert response.status_code == expected_status, path

    database_session.expire_all()
    assert database_session.scalar(count_runs) == before


def test_get_warehouse_metrics(admin: dict[str, str]):
    response = client.get("/api/v1/warehouse/metrics", headers=admin)
    assert response.status_code == 200
    data = response.json()
    assert "canonical_products_count" in data
    assert "product_listings_count" in data
    assert "price_history_observations_count" in data
    assert "platform_summary" in data
    assert "data_health" in data


def test_scrape_run_lifecycle(admin: dict[str, str]):
    # 1. Start a scrape run
    start_res = client.post(
        "/api/v1/warehouse/scrape-runs/start",
        headers=admin,
        json={"platform": "PriceOyeTest", "triggered_by": "MANUAL"},
    )
    assert start_res.status_code == 201
    run_data = start_res.json()
    run_id = run_data["id"]
    assert run_data["status"] == "RUNNING"
    assert run_data["platform"] == "PriceOyeTest"

    # 2. Finish the scrape run
    finish_res = client.post(
        f"/api/v1/warehouse/scrape-runs/{run_id}/finish",
        headers=admin,
        json={
            "status": "SUCCESS",
            "items_scraped": 25,
            "items_failed": 0,
            "error_message": None,
        },
    )
    assert finish_res.status_code == 200
    finished_data = finish_res.json()
    assert finished_data["status"] == "SUCCESS"
    assert finished_data["items_scraped"] == 25

    # 3. Verify in scrape runs list
    list_res = client.get(
        "/api/v1/warehouse/scrape-runs?limit=10",
        headers=admin,
    )
    assert list_res.status_code == 200
    runs = list_res.json()
    assert any(r["id"] == run_id for r in runs)


def test_warehouse_data_audit(admin: dict[str, str]):
    audit_res = client.post(
        "/api/v1/warehouse/maintenance/audit",
        headers=admin,
    )
    assert audit_res.status_code == 200
    report = audit_res.json()
    assert "health_score_percentage" in report
    assert "total_canonical_products" in report
    # The audit and the metrics card grade the same score with the same
    # words; they used to disagree ("DEGRADED" against "NEEDS_ATTENTION").
    assert report["status"] in [
        "EXCELLENT",
        "GOOD",
        "NEEDS_ATTENTION",
    ]

    metrics_res = client.get("/api/v1/warehouse/metrics", headers=admin)
    assert metrics_res.status_code == 200
    metrics = metrics_res.json()

    assert set(metrics["data_health"]).issuperset(
        {"health_score_percentage", "status"}
    )


def test_health_score_counts_stale_listings_and_an_idle_scheduler():
    from app.api.routes.warehouse import SCHEDULER_IDLE_PENALTY, compute_health_score

    # 10 of 100 listings have a problem (stale counts as one), scheduler ran 2h ago.
    assert compute_health_score(total_listings=100, issue_count=10, hours_since_scheduler_run=2) == 90.0
    # Same data, but no scheduled crawl for two days, or never.
    assert compute_health_score(total_listings=100, issue_count=10, hours_since_scheduler_run=48) == 90.0 - SCHEDULER_IDLE_PENALTY
    assert compute_health_score(total_listings=100, issue_count=10, hours_since_scheduler_run=None) == 90.0 - SCHEDULER_IDLE_PENALTY
    assert compute_health_score(total_listings=0, issue_count=0, hours_since_scheduler_run=1) == 100.0
    assert compute_health_score(total_listings=10, issue_count=30, hours_since_scheduler_run=None) == 0.0


def test_metrics_report_freshness(admin: dict[str, str]):
    health = client.get("/api/v1/warehouse/metrics", headers=admin).json()["data_health"]
    assert {"stale_available_listings_count", "hours_since_scheduler_run", "scheduler_idle"} <= set(health)
