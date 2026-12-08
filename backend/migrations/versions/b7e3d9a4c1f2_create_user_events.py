"""create user events for behaviour-based recommendations

Revision ID: b7e3d9a4c1f2
Revises: a1f4c8e2b7d3
Create Date: 2026-12-08

Adds one new table; no existing table or row is changed.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b7e3d9a4c1f2"
down_revision: Union[str, Sequence[str], None] = "a1f4c8e2b7d3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "user_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("event_type", sa.String(length=20), nullable=False),
        sa.Column("canonical_product_id", sa.BigInteger(), nullable=True),
        sa.Column("search_query", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "event_type IN ('product_view', 'search', 'compare', 'outbound_click')",
            name="ck_user_events_type",
        ),
        sa.CheckConstraint(
            "(event_type = 'search' AND search_query IS NOT NULL AND canonical_product_id IS NULL) "
            "OR (event_type <> 'search' AND canonical_product_id IS NOT NULL AND search_query IS NULL)",
            name="ck_user_events_target",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["canonical_product_id"], ["canonical_products.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_user_events_user_created", "user_events", ["user_id", "created_at"])
    op.create_index("ix_user_events_created", "user_events", ["created_at"])
    op.create_index("ix_user_events_canonical_product_id", "user_events", ["canonical_product_id"])


def downgrade() -> None:
    op.drop_index("ix_user_events_canonical_product_id", table_name="user_events")
    op.drop_index("ix_user_events_created", table_name="user_events")
    op.drop_index("ix_user_events_user_created", table_name="user_events")
    op.drop_table("user_events")
