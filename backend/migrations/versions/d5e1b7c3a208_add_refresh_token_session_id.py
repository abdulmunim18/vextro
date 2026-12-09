"""add refresh token session id

Revision ID: d5e1b7c3a208
Revises: c3d7a9e215f4

Access tokens now name the sign-in session they belong to, so logging out
ends them at once. Existing rows keep NULL and get an id at their next
rotation.
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "d5e1b7c3a208"
down_revision: str | None = "c3d7a9e215f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "refresh_tokens",
        sa.Column("session_id", sa.String(36), nullable=True),
    )
    op.create_index(
        "ix_refresh_tokens_session_id",
        "refresh_tokens",
        ["session_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_refresh_tokens_session_id", table_name="refresh_tokens")
    op.drop_column("refresh_tokens", "session_id")
