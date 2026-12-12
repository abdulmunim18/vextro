import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from pwdlib import PasswordHash

from app.core.config import settings


password_hasher = PasswordHash.recommended()


def validate_password_strength(password: str) -> str:
    """Validate the VEXTRO password policy."""

    if len(password) < 8:
        raise ValueError(
            "Password must contain at least 8 characters."
        )

    if len(password) > 128:
        raise ValueError(
            "Password cannot exceed 128 characters."
        )

    if not any(
        character.islower()
        for character in password
    ):
        raise ValueError(
            "Password must contain at least one lowercase letter."
        )

    if not any(
        character.isupper()
        for character in password
    ):
        raise ValueError(
            "Password must contain at least one uppercase letter."
        )

    if not any(
        character.isdigit()
        for character in password
    ):
        raise ValueError(
            "Password must contain at least one number."
        )

    if not any(
        not character.isalnum()
        for character in password
    ):
        raise ValueError(
            "Password must contain at least one special character."
        )

    return password


def hash_password(plain_password: str) -> str:
    """Convert a plain password into a secure Argon2 hash."""

    return password_hasher.hash(plain_password)


def verify_password(
    plain_password: str,
    password_hash: str,
) -> bool:
    """Check whether a plain password matches its stored hash."""

    return password_hasher.verify(
        plain_password,
        password_hash,
    )


def create_access_token(
    *,
    user_id: int,
    roles: list[str],
    session_id: str | None = None,
) -> tuple[str, int]:
    """Create a signed JWT access token.

    ``session_id`` ties the token to its sign-in session, so the token stops
    working when that session is logged out.
    """

    token_lifetime = timedelta(
        minutes=settings.access_token_expire_minutes
    )

    issued_at = datetime.now(timezone.utc)
    expires_at = issued_at + token_lifetime

    payload = {
        "sub": str(user_id),
        "roles": roles,
        "type": "access",
        "iat": issued_at,
        "exp": expires_at,
    }
    if session_id is not None:
        payload["sid"] = session_id

    access_token = jwt.encode(
        payload,
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )

    return (
        access_token,
        int(token_lifetime.total_seconds()),
    )


def generate_refresh_token() -> str:
    """Generate a secure opaque refresh token."""

    return secrets.token_urlsafe(48)


def hash_refresh_token(
    refresh_token: str,
) -> str:
    """Create a SHA-256 hash for database storage."""

    return hashlib.sha256(
        refresh_token.encode("utf-8")
    ).hexdigest()


def generate_opaque_token() -> str:
    """Generate a high-entropy token for short-lived auth actions."""

    return secrets.token_urlsafe(48)


def generate_email_otp() -> str:
    """Generate a zero-padded six digit email verification code."""

    return f"{secrets.randbelow(1_000_000):06d}"


def hash_auth_token(token: str) -> str:
    """Hash an OTP or opaque action token before persistence."""

    return hashlib.sha256(
        f"{settings.jwt_secret_key}:{token}".encode("utf-8")
    ).hexdigest()
