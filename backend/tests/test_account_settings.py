"""A signed-in user changing their own name, username and password."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User


TEST_PASSWORD = "StrongPassword123!"
NEW_PASSWORD = "EvenStronger456!"


def _account(client: TestClient) -> dict[str, str]:
    email = f"account-{uuid4().hex[:12]}@example.com"
    assert client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": TEST_PASSWORD,
            "account_type": "sme",
        },
    ).status_code == 202
    assert client.post(
        "/api/v1/auth/verify-email",
        json={"email": email, "otp": "123456"},
    ).status_code == 201
    session = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": TEST_PASSWORD},
    ).json()
    return {
        "email": email,
        "refresh_token": session["refresh_token"],
        "Authorization": f"Bearer {session['access_token']}",
    }


def _headers(account: dict[str, str]) -> dict[str, str]:
    return {"Authorization": account["Authorization"]}


def test_profile_changes_are_normalized_and_persist(
    client: TestClient,
) -> None:
    account = _account(client)
    username = f"Shop.{uuid4().hex[:8]}"

    response = client.patch(
        "/api/v1/auth/me",
        headers=_headers(account),
        json={"full_name": "  Ali Raza  ", "username": username},
    )

    assert response.status_code == 200
    profile = client.get(
        "/api/v1/auth/me", headers=_headers(account)
    ).json()
    assert profile["full_name"] == "Ali Raza"
    assert profile["username"] == username.lower()
    assert profile["has_password"] is True
    assert profile["email"] == account["email"]


def test_omitted_fields_are_kept_and_username_can_be_cleared(
    client: TestClient,
) -> None:
    account = _account(client)
    username = f"u{uuid4().hex[:10]}"
    client.patch(
        "/api/v1/auth/me",
        headers=_headers(account),
        json={"username": username},
    )

    renamed = client.patch(
        "/api/v1/auth/me",
        headers=_headers(account),
        json={"full_name": "Renamed Owner"},
    ).json()
    assert renamed["username"] == username

    cleared = client.patch(
        "/api/v1/auth/me",
        headers=_headers(account),
        json={"username": ""},
    ).json()
    assert cleared["username"] is None
    assert cleared["full_name"] == "Renamed Owner"


def test_username_is_unique_regardless_of_case(
    client: TestClient,
) -> None:
    first, second = _account(client), _account(client)
    username = f"shop{uuid4().hex[:8]}"
    assert client.patch(
        "/api/v1/auth/me",
        headers=_headers(first),
        json={"username": username},
    ).status_code == 200

    response = client.patch(
        "/api/v1/auth/me",
        headers=_headers(second),
        json={"username": username.upper()},
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "USERNAME_TAKEN"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"full_name": None},
        {"full_name": " "},
        {"username": "ab"},
        {"username": "1shop"},
        {"username": "my shop"},
        {"email": "someone-else@example.com"},
        {"roles": ["admin"]},
    ],
)
def test_invalid_or_protected_profile_fields_are_rejected(
    client: TestClient,
    payload: dict[str, object],
) -> None:
    account = _account(client)

    response = client.patch(
        "/api/v1/auth/me", headers=_headers(account), json=payload
    )

    assert response.status_code == 422


def test_password_change_replaces_every_other_session(
    client: TestClient,
) -> None:
    account = _account(client)

    response = client.post(
        "/api/v1/auth/me/password",
        headers=_headers(account),
        json={
            "current_password": TEST_PASSWORD,
            "new_password": NEW_PASSWORD,
        },
    )

    assert response.status_code == 200
    # The old refresh token is revoked; the one returned here works.
    assert client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": account["refresh_token"]},
    ).status_code == 401
    assert client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": response.json()["refresh_token"]},
    ).status_code == 200
    for password, expected in ((TEST_PASSWORD, 401), (NEW_PASSWORD, 200)):
        assert client.post(
            "/api/v1/auth/login",
            json={"email": account["email"], "password": password},
        ).status_code == expected


@pytest.mark.parametrize(
    ("current", "new", "status_code", "code"),
    [
        ("WrongPassword1!", NEW_PASSWORD, 400, "INCORRECT_PASSWORD"),
        (TEST_PASSWORD, TEST_PASSWORD, 400, "PASSWORD_UNCHANGED"),
        (TEST_PASSWORD, "weakpassword", 422, None),
    ],
)
def test_rejected_password_change_keeps_the_session(
    client: TestClient,
    current: str,
    new: str,
    status_code: int,
    code: str | None,
) -> None:
    account = _account(client)

    response = client.post(
        "/api/v1/auth/me/password",
        headers=_headers(account),
        json={"current_password": current, "new_password": new},
    )

    assert response.status_code == status_code
    if code:
        assert response.json()["detail"]["code"] == code
    assert client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": account["refresh_token"]},
    ).status_code == 200


def test_provider_only_account_cannot_set_a_password_here(
    client: TestClient,
    database_session: Session,
) -> None:
    account = _account(client)
    user = database_session.scalar(
        select(User).where(User.email == account["email"])
    )
    user.password_hash = None
    database_session.commit()

    assert client.get(
        "/api/v1/auth/me", headers=_headers(account)
    ).json()["has_password"] is False
    response = client.post(
        "/api/v1/auth/me/password",
        headers=_headers(account),
        json={"current_password": "anything", "new_password": NEW_PASSWORD},
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "PASSWORD_NOT_SET"


def test_account_settings_require_authentication(
    client: TestClient,
) -> None:
    assert client.patch(
        "/api/v1/auth/me", json={"full_name": "Nobody"}
    ).status_code == 401
    assert client.post(
        "/api/v1/auth/me/password",
        json={"current_password": "x", "new_password": NEW_PASSWORD},
    ).status_code == 401
