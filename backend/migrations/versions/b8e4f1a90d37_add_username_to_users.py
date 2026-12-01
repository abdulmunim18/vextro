"""add an optional username to users

Additive and reversible: every existing account keeps a NULL username and
sign-in continues to use the email address.

Revision ID: b8e4f1a90d37
Revises: a6b9d3e72c14
Create Date: 2026-11-30
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "b8e4f1a90d37"
down_revision: str | None = "a6b9d3e72c14"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("username", sa.String(length=30), nullable=True),
    )
    op.create_index(
        "ix_users_username",
        "users",
        ["username"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_users_username", table_name="users")
    op.drop_column("users", "username")
