"""create currency rates

Revision ID: c3d7a9e215f4
Revises: b8e4f1a90d37
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "c3d7a9e215f4"
down_revision: str | None = "b8e4f1a90d37"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "currency_rates",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("rate_to_pkr", sa.Numeric(18, 6), nullable=False),
        sa.Column("source", sa.String(120), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("rate_to_pkr > 0", name="ck_currency_rates_rate_positive"),
        sa.CheckConstraint("char_length(currency) = 3", name="ck_currency_rates_currency_length"),
        sa.UniqueConstraint("currency", "effective_date", name="uq_currency_rates_currency_date"),
    )


def downgrade() -> None:
    op.drop_table("currency_rates")
