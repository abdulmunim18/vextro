"""Security headers on API responses, and what the public health check says."""

from fastapi.testclient import TestClient

from app.core.config import Settings


def test_api_responses_carry_security_headers(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert "default-src 'none'" in response.headers["Content-Security-Policy"]


def test_auth_responses_are_not_cached(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "WrongPassword123!"},
    )

    assert response.status_code == 401
    assert response.headers["Cache-Control"] == "no-store"
    assert "X-Frame-Options" in response.headers


def test_database_health_does_not_describe_the_database(
    client: TestClient,
    monkeypatch,
) -> None:
    from tests.conftest import test_engine

    # The route opens its own connection; point it at the test database.
    monkeypatch.setattr("app.api.routes.health.engine", test_engine)
    response = client.get("/database/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_debug_is_off_unless_asked_for(monkeypatch) -> None:
    monkeypatch.delenv("APP_DEBUG", raising=False)

    settings = Settings(_env_file=None, db_password="x", jwt_secret_key="y")

    assert settings.app_debug is False
