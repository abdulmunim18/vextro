from uuid import uuid4
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.core.config import settings
from app.models.role import Role
from app.models.user import User
from app.services.oauth_service import OAuthIdentity


TEST_PASSWORD = "StrongPassword123!"


def unique_email(prefix: str) -> str:
    """Generate a unique email for each test."""

    return f"{prefix}-{uuid4().hex}@example.com"


def register_user(
    client: TestClient,
    *,
    email: str,
    account_type: str = "consumer",
) -> dict[str, object]:
    """Register a test user."""

    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": TEST_PASSWORD,
            "account_type": account_type,
        },
    )

    assert response.status_code == 202

    verification_response = client.post(
        "/api/v1/auth/verify-email",
        json={"email": email, "otp": "123456"},
    )
    assert verification_response.status_code == 201
    return verification_response.json()


def login_user(
    client: TestClient,
    *,
    email: str,
    password: str = TEST_PASSWORD,
) -> dict[str, object]:
    """Log in a test user."""

    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": password,
        },
    )

    assert response.status_code == 200

    return response.json()


def authorization_header(
    access_token: str,
) -> dict[str, str]:
    """Create a Bearer authorization header."""

    return {
        "Authorization": f"Bearer {access_token}",
    }


def test_register_consumer_and_hash_password(
    client: TestClient,
    database_session: Session,
) -> None:
    email = unique_email("consumer")

    response_data = register_user(
        client,
        email=email,
    )

    assert response_data["email"] == email
    assert response_data["roles"] == ["consumer"]
    assert response_data["is_active"] is True
    assert response_data["is_verified"] is True
    assert response_data["full_name"].startswith("Consumer ")

    user = database_session.scalar(
        select(User).where(User.email == email)
    )

    assert user is not None
    assert user.password_hash != TEST_PASSWORD
    assert user.password_hash.startswith("$argon2")


def test_duplicate_email_is_blocked_without_revealing_the_account(
    client: TestClient,
    database_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    notices: list[dict[str, str]] = []
    monkeypatch.setattr(
        "app.services.auth_service.send_existing_account_email",
        lambda **kwargs: notices.append(kwargs),
    )
    email = unique_email("duplicate")

    register_user(
        client,
        email=email,
    )

    duplicate_response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Duplicate User",
            "email": email,
            "password": "AnotherPassword123!",
            "account_type": "consumer",
        },
    )
    new_response = client.post(
        "/api/v1/auth/register",
        json={
            "email": unique_email("fresh"),
            "password": "AnotherPassword123!",
            "account_type": "consumer",
        },
    )

    # The same answer as for an email nobody uses.
    assert duplicate_response.status_code == new_response.status_code == 202
    assert duplicate_response.json().keys() == new_response.json().keys()
    assert duplicate_response.json()["email"] == email

    # The owner is told by email, and the account itself is unchanged.
    assert [notice["recipient"] for notice in notices] == [email]
    assert notices[0]["reset_url"].endswith("/forgot-password")
    assert database_session.scalars(select(User).where(User.email == email)).all().__len__() == 1
    login_user(client, email=email)

    # A code for the duplicate signup does not create a second account.
    assert client.post(
        "/api/v1/auth/verify-email",
        json={"email": email, "otp": "123456"},
    ).status_code in {400, 409}

    # Repeating it at once waits exactly like a new signup does.
    def signup(address: str):
        return client.post(
            "/api/v1/auth/register",
            json={"email": address, "password": TEST_PASSWORD, "account_type": "consumer"},
        )

    again = signup(email)
    pending = unique_email("pending")
    assert signup(pending).status_code == 202
    again_new = signup(pending)
    assert again.status_code == again_new.status_code == 429
    assert again.json() == again_new.json()


def test_public_admin_registration_is_blocked(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Public Admin",
            "email": unique_email("public-admin"),
            "password": TEST_PASSWORD,
            "account_type": "admin",
        },
    )

    assert response.status_code == 422


def test_login_and_current_user(
    client: TestClient,
) -> None:
    email = unique_email("login")

    register_user(
        client,
        email=email,
    )

    wrong_password_response = client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": "WrongPassword123!",
        },
    )

    assert wrong_password_response.status_code == 401

    login_data = login_user(
        client,
        email=email,
    )

    no_token_response = client.get(
        "/api/v1/auth/me"
    )

    assert no_token_response.status_code == 401

    me_response = client.get(
        "/api/v1/auth/me",
        headers=authorization_header(
            str(login_data["access_token"])
        ),
    )

    assert me_response.status_code == 200
    assert me_response.json()["email"] == email
    assert me_response.json()["roles"] == ["consumer"]


def _wrong_login(client: TestClient, email: str):
    return client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "WrongPassword123!"},
    )


def test_login_is_refused_after_too_many_wrong_passwords(
    client: TestClient,
) -> None:
    email = unique_email("guess")
    register_user(client, email=email)

    for _ in range(settings.login_max_failures_per_account):
        assert _wrong_login(client, email).status_code == 401

    blocked = _wrong_login(client, email)
    assert blocked.status_code == 429
    assert blocked.json()["detail"]["code"] == "TOO_MANY_LOGIN_ATTEMPTS"
    assert 0 < int(blocked.headers["Retry-After"]) <= settings.login_failure_window_seconds

    # Even the right password waits, so guessing cannot simply go on.
    right = client.post(
        "/api/v1/auth/login",
        json={"email": email.upper(), "password": TEST_PASSWORD},
    )
    assert right.status_code == 429

    # Another account is not affected by this one's lock.
    other = unique_email("other")
    register_user(client, email=other)
    login_user(client, email=other)


def test_successful_login_clears_the_failure_count(
    client: TestClient,
) -> None:
    email = unique_email("typo")
    register_user(client, email=email)

    for _ in range(settings.login_max_failures_per_account - 1):
        assert _wrong_login(client, email).status_code == 401
    login_user(client, email=email)

    for _ in range(settings.login_max_failures_per_account - 1):
        assert _wrong_login(client, email).status_code == 401
    login_user(client, email=email)


def test_one_address_cannot_guess_across_many_accounts(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "login_max_failures_per_address", 4)
    for _ in range(4):
        assert _wrong_login(client, unique_email("spray")).status_code == 401
    assert _wrong_login(client, unique_email("spray")).status_code == 429


def test_login_lock_ends_when_the_window_passes() -> None:
    from app.core.login_throttle import LoginThrottle

    now = [1000.0]
    throttle = LoginThrottle(clock=lambda: now[0])
    limits = dict(max_per_account=3, max_per_address=100, window_seconds=600)
    for _ in range(3):
        throttle.record_failure(email="a@example.com", address="1.2.3.4")
        now[0] += 10
    wait = throttle.retry_after(email="A@example.com", address="1.2.3.4", **limits)
    assert wait == 600 - 30 + 1
    now[0] += wait
    assert throttle.retry_after(email="a@example.com", address="1.2.3.4", **limits) is None


def test_consumer_role_access(
    client: TestClient,
) -> None:
    email = unique_email("consumer-access")

    register_user(
        client,
        email=email,
        account_type="consumer",
    )

    login_data = login_user(
        client,
        email=email,
    )

    headers = authorization_header(
        str(login_data["access_token"])
    )

    assert client.get(
        "/api/v1/access/consumer",
        headers=headers,
    ).status_code == 200

    assert client.get(
        "/api/v1/access/sme",
        headers=headers,
    ).status_code == 403

    assert client.get(
        "/api/v1/access/admin",
        headers=headers,
    ).status_code == 403


def test_sme_role_access(
    client: TestClient,
) -> None:
    email = unique_email("sme-access")

    register_user(
        client,
        email=email,
        account_type="sme",
    )

    login_data = login_user(
        client,
        email=email,
    )

    headers = authorization_header(
        str(login_data["access_token"])
    )

    assert client.get(
        "/api/v1/access/consumer",
        headers=headers,
    ).status_code == 403

    assert client.get(
        "/api/v1/access/sme",
        headers=headers,
    ).status_code == 200

    assert client.get(
        "/api/v1/access/admin",
        headers=headers,
    ).status_code == 403


def test_admin_role_access(
    client: TestClient,
    database_session: Session,
) -> None:
    email = unique_email("admin-access")

    admin_role = database_session.scalar(
        select(Role).where(Role.name == "admin")
    )

    assert admin_role is not None

    admin_user = User(
        full_name="Automated Admin",
        email=email,
        password_hash=hash_password(TEST_PASSWORD),
        is_verified=True,
    )

    admin_user.roles.append(admin_role)

    database_session.add(admin_user)
    database_session.commit()

    login_data = login_user(
        client,
        email=email,
    )

    headers = authorization_header(
        str(login_data["access_token"])
    )

    assert client.get(
        "/api/v1/access/consumer",
        headers=headers,
    ).status_code == 403

    assert client.get(
        "/api/v1/access/sme",
        headers=headers,
    ).status_code == 403

    assert client.get(
        "/api/v1/access/admin",
        headers=headers,
    ).status_code == 200


def test_refresh_rotation_and_logout(
    client: TestClient,
) -> None:
    email = unique_email("refresh")

    register_user(
        client,
        email=email,
    )

    login_data = login_user(
        client,
        email=email,
    )

    old_refresh_token = str(
        login_data["refresh_token"]
    )

    refresh_response = client.post(
        "/api/v1/auth/refresh",
        json={
            "refresh_token": old_refresh_token,
        },
    )

    assert refresh_response.status_code == 200

    refreshed_data = refresh_response.json()

    new_refresh_token = str(
        refreshed_data["refresh_token"]
    )

    assert new_refresh_token != old_refresh_token

    old_token_response = client.post(
        "/api/v1/auth/refresh",
        json={
            "refresh_token": old_refresh_token,
        },
    )

    assert old_token_response.status_code == 401

    logout_response = client.post(
        "/api/v1/auth/logout",
        json={
            "refresh_token": new_refresh_token,
        },
    )

    assert logout_response.status_code == 204

    logged_out_token_response = client.post(
        "/api/v1/auth/refresh",
        json={
            "refresh_token": new_refresh_token,
        },
    )

    assert logged_out_token_response.status_code == 401


def test_logout_ends_the_sessions_access_tokens_at_once(
    client: TestClient,
) -> None:
    email = unique_email("logout-access")
    register_user(client, email=email)

    first = login_user(client, email=email)
    other_device = login_user(client, email=email)
    first_access = authorization_header(str(first["access_token"]))
    assert client.get("/api/v1/auth/me", headers=first_access).status_code == 200

    # The token from before a rotation belongs to the same session.
    rotated = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": first["refresh_token"]},
    ).json()
    rotated_access = authorization_header(str(rotated["access_token"]))
    assert client.get("/api/v1/auth/me", headers=first_access).status_code == 200
    assert client.get("/api/v1/auth/me", headers=rotated_access).status_code == 200

    assert client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": rotated["refresh_token"]},
    ).status_code == 204

    for headers in (first_access, rotated_access):
        ended = client.get("/api/v1/auth/me", headers=headers)
        assert ended.status_code == 401
        assert "session has ended" in ended.json()["detail"]["message"]

    # Logging out on one device leaves the other signed in.
    other_access = authorization_header(str(other_device["access_token"]))
    assert client.get("/api/v1/auth/me", headers=other_access).status_code == 200


def test_tokens_without_a_session_still_work_until_they_expire(
    client: TestClient,
    database_session: Session,
) -> None:
    from app.core.security import create_access_token

    email = unique_email("old-token")
    register_user(client, email=email)
    user = database_session.scalar(select(User).where(User.email == email))
    token, _ = create_access_token(user_id=user.id, roles=["consumer"])
    assert client.get("/api/v1/auth/me", headers=authorization_header(token)).status_code == 200


def test_signup_is_pending_until_correct_otp(
    client: TestClient,
    database_session: Session,
) -> None:
    email = unique_email("pending")
    response = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Pending User",
            "email": email,
            "password": TEST_PASSWORD,
            "account_type": "consumer",
        },
    )
    assert response.status_code == 202
    assert database_session.scalar(
        select(User).where(User.email == email)
    ) is None

    wrong = client.post(
        "/api/v1/auth/verify-email",
        json={"email": email, "otp": "000000"},
    )
    assert wrong.status_code == 400

    verified = client.post(
        "/api/v1/auth/verify-email",
        json={"email": email, "otp": "123456"},
    )
    assert verified.status_code == 201
    assert verified.json()["is_verified"] is True


def test_password_reset_link_is_single_use(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = unique_email("password-reset")
    register_user(client, email=email)
    delivered: dict[str, str] = {}

    def capture_reset_email(**kwargs: str) -> None:
        delivered.update(kwargs)

    monkeypatch.setattr(
        "app.services.auth_service.send_password_reset_email",
        capture_reset_email,
    )
    request = client.post(
        "/api/v1/auth/forgot-password",
        json={"email": email},
    )
    assert request.status_code == 202
    token = parse_qs(
        urlparse(delivered["reset_url"]).query
    )["token"][0]
    new_password = "NewStrongPassword456!"

    reset = client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "new_password": new_password},
    )
    assert reset.status_code == 200
    assert client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": TEST_PASSWORD},
    ).status_code == 401
    assert client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": new_password},
    ).status_code == 200
    assert client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "new_password": TEST_PASSWORD},
    ).status_code == 400


def test_social_login_creates_verified_user_and_code_is_single_use(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = "google"
    monkeypatch.setattr(settings, "google_oauth_client_id", "test-client")
    monkeypatch.setattr(settings, "google_oauth_client_secret", "test-secret")
    email = unique_email(provider)
    identity = OAuthIdentity(
        provider=provider,
        subject=f"{provider}-subject-{uuid4().hex}",
        email=email,
        full_name=f"{provider.title()} User",
    )
    monkeypatch.setattr(
        "app.services.oauth_service._fetch_google_identity",
        lambda _code: identity,
    )

    authorization = client.get(
        f"/api/v1/auth/oauth/{provider}/authorize",
        follow_redirects=False,
    )
    assert authorization.status_code == 307
    assert parse_qs(
        urlparse(authorization.headers["location"]).query
    )["scope"] == ["openid email"]
    state = parse_qs(
        urlparse(authorization.headers["location"]).query
    )["state"][0]

    callback = client.get(
        f"/api/v1/auth/oauth/{provider}/callback",
        params={"state": state, "code": "provider-code"},
        follow_redirects=False,
    )
    assert callback.status_code == 303
    login_code = parse_qs(
        urlparse(callback.headers["location"]).query
    )["code"][0]
    exchange = client.post(
        "/api/v1/auth/oauth/exchange",
        json={"code": login_code},
    )
    assert exchange.status_code == 200
    assert exchange.json()["user"]["email"] == email
    assert exchange.json()["user"]["is_verified"] is True
    assert client.post(
        "/api/v1/auth/oauth/exchange",
        json={"code": login_code},
    ).status_code == 401


def test_facebook_oauth_is_not_supported(client: TestClient) -> None:
    response = client.get(
        "/api/v1/auth/oauth/facebook/authorize",
        follow_redirects=False,
    )

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "OAUTH_PROVIDER_UNSUPPORTED"
