"""create consumer product watchlist

Revision ID: a6b9d3e72c14
Revises: c4d8e2a91f70
Create Date: 2026-11-30
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "a6b9d3e72c14"
down_revision: str | None = "c4d8e2a91f70"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "consumer_watchlist_items",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "user_id",
            sa.BigInteger(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "canonical_product_id",
            sa.BigInteger(),
            sa.ForeignKey("canonical_products.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "user_id",
            "canonical_product_id",
            name="uq_consumer_watchlist_user_product",
        ),
    )
    op.create_index(
        "ix_consumer_watchlist_items_canonical_product_id",
        "consumer_watchlist_items",
        ["canonical_product_id"],
    )
    op.create_index(
        "ix_consumer_watchlist_user_created",
        "consumer_watchlist_items",
        ["user_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_consumer_watchlist_user_created",
        table_name="consumer_watchlist_items",
    )
    op.drop_index(
        "ix_consumer_watchlist_items_canonical_product_id",
        table_name="consumer_watchlist_items",
    )
    op.drop_table("consumer_watchlist_items")
