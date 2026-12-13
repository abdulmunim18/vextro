"""add proxy stats to scrape runs

Revision ID: e5b1c7d93a20
Revises: c3d7a9e215f4
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "e5b1c7d93a20"
down_revision: str | None = "c3d7a9e215f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # One entry per proxy the run used: masked address, requests, successes,
    # failures, blocks, average latency and state. Empty for runs that went
    # out from the machine's own connection.
    op.add_column(
        "scrape_runs",
        sa.Column("proxy_stats", postgresql.JSONB(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("scrape_runs", "proxy_stats")
