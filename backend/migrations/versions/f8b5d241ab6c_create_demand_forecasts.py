"""create demand forecasts

Revision ID: f8b5d241ab6c
Revises: e7a2b35c9f81
Create Date: 2026-10-07
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "f8b5d241ab6c"
down_revision: str | None = "e7a2b35c9f81"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "demand_forecasts",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("business_product_id", sa.BigInteger(), nullable=False),
        sa.Column("model_name", sa.String(length=80), nullable=False),
        sa.Column("model_version", sa.String(length=80), nullable=False),
        sa.Column("forecast_period", sa.String(length=10), nullable=False),
        sa.Column("horizon_periods", sa.Integer(), nullable=False),
        sa.Column("training_observation_count", sa.Integer(), nullable=False),
        sa.Column("training_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("training_ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("mae", sa.Numeric(14, 2), nullable=True),
        sa.Column("rmse", sa.Numeric(14, 2), nullable=True),
        sa.Column("mape", sa.Numeric(8, 2), nullable=True),
        sa.Column("confidence", sa.String(10), nullable=False),
        sa.Column("expected_units_total", sa.Numeric(14, 2), nullable=False),
        sa.Column("average_daily_demand", sa.Numeric(14, 2), nullable=False),
        sa.Column("demand_std_dev", sa.Numeric(14, 2), nullable=False),
        sa.Column("safety_stock", sa.Integer(), nullable=False),
        sa.Column("reorder_point", sa.Integer(), nullable=False),
        sa.Column("recommended_stock_level", sa.Integer(), nullable=False),
        sa.Column("lead_time_days", sa.Integer(), nullable=False),
        sa.Column("service_level", sa.Numeric(4, 2), nullable=False),
        sa.Column("seasonality_detected", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("forecast_points", postgresql.JSONB(), nullable=False),
        sa.Column("limitations", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("horizon_periods > 0", name="ck_demand_forecasts_horizon_positive"),
        sa.CheckConstraint("training_observation_count > 0", name="ck_demand_forecasts_observations_positive"),
        sa.CheckConstraint(
            "forecast_period IN ('day', 'week', 'month')",
            name="ck_demand_forecasts_period_valid",
        ),
        sa.CheckConstraint(
            "confidence IN ('low', 'medium', 'high')",
            name="ck_demand_forecasts_confidence_valid",
        ),
        sa.CheckConstraint("safety_stock >= 0", name="ck_demand_forecasts_safety_stock_non_negative"),
        sa.CheckConstraint("reorder_point >= 0", name="ck_demand_forecasts_reorder_non_negative"),
        sa.CheckConstraint("recommended_stock_level >= 0", name="ck_demand_forecasts_stock_non_negative"),
        sa.CheckConstraint("lead_time_days > 0", name="ck_demand_forecasts_lead_time_positive"),
        sa.CheckConstraint(
            "service_level > 0 AND service_level <= 1",
            name="ck_demand_forecasts_service_level_range",
        ),
        sa.ForeignKeyConstraint(
            ["business_product_id"],
            ["business_products.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_demand_forecasts_product_active",
        "demand_forecasts",
        ["business_product_id", "is_active", "generated_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_demand_forecasts_product_active", table_name="demand_forecasts")
    op.drop_table("demand_forecasts")
