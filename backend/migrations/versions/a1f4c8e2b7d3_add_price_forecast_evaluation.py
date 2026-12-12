"""add price forecast evaluation fields

Revision ID: a1f4c8e2b7d3
Revises: d9b2e6f4a1c7
Create Date: 2026-12-08

Adds nullable columns only, so existing forecasts keep working unchanged.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "a1f4c8e2b7d3"
down_revision: Union[str, Sequence[str], None] = "d9b2e6f4a1c7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("price_forecasts", sa.Column("wape", sa.Numeric(8, 2), nullable=True))
    op.add_column("price_forecasts", sa.Column("relative_mae", sa.Numeric(8, 4), nullable=True))
    op.add_column(
        "price_forecasts",
        sa.Column("evaluation", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.create_check_constraint(
        "ck_price_forecasts_wape_non_negative",
        "price_forecasts",
        "wape IS NULL OR wape >= 0",
    )
    op.create_check_constraint(
        "ck_price_forecasts_relative_mae_non_negative",
        "price_forecasts",
        "relative_mae IS NULL OR relative_mae >= 0",
    )


def downgrade() -> None:
    op.drop_constraint("ck_price_forecasts_relative_mae_non_negative", "price_forecasts", type_="check")
    op.drop_constraint("ck_price_forecasts_wape_non_negative", "price_forecasts", type_="check")
    op.drop_column("price_forecasts", "evaluation")
    op.drop_column("price_forecasts", "relative_mae")
    op.drop_column("price_forecasts", "wape")
