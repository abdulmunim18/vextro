from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.refresh_token import RefreshToken


def create_refresh_token_record(
    database_session: Session,
    *,
    user_id: int,
    token_hash: str,
    expires_at: datetime,
    session_id: str | None = None,
) -> RefreshToken:
    """Store a hashed refresh-token session."""

    refresh_token_record = RefreshToken(
        user_id=user_id,
        token_hash=token_hash,
        expires_at=expires_at,
        session_id=session_id,
    )

    database_session.add(refresh_token_record)

    try:
        database_session.commit()
    except IntegrityError:
        database_session.rollback()
        raise

    database_session.refresh(refresh_token_record)

    return refresh_token_record


def get_refresh_token_by_hash(
    database_session: Session,
    token_hash: str,
) -> RefreshToken | None:
    """Return and lock a refresh-token record."""

    statement = (
        select(RefreshToken)
        .where(RefreshToken.token_hash == token_hash)
        .with_for_update()
    )

    return database_session.scalar(statement)


def rotate_refresh_token_record(
    database_session: Session,
    *,
    current_token: RefreshToken,
    new_token_hash: str,
    new_expires_at: datetime,
) -> RefreshToken:
    """Revoke the old token and store its replacement."""

    current_token.revoked_at = datetime.now(timezone.utc)

    new_token = RefreshToken(
        user_id=current_token.user_id,
        token_hash=new_token_hash,
        expires_at=new_expires_at,
        # Rows from before session ids existed start a session here.
        session_id=current_token.session_id or str(uuid4()),
    )

    database_session.add(new_token)

    try:
        database_session.commit()
    except IntegrityError:
        database_session.rollback()
        raise

    database_session.refresh(new_token)

    return new_token


def revoke_refresh_token_record(
    database_session: Session,
    refresh_token_record: RefreshToken,
) -> None:
    """Revoke an active refresh-token session."""

    if refresh_token_record.revoked_at is None:
        refresh_token_record.revoked_at = datetime.now(
            timezone.utc
        )

    database_session.commit()


def session_is_active(
    database_session: Session,
    session_id: str,
) -> bool:
    """Return whether this sign-in session still has a usable refresh token.

    Rotation keeps exactly one unrevoked row per session, and logout revokes
    it, so after logout the session has none.
    """

    statement = select(
        exists().where(
            RefreshToken.session_id == session_id,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at > datetime.now(timezone.utc),
        )
    )
    return bool(database_session.scalar(statement))
