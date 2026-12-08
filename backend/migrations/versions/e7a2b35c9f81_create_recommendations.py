"""create recommendations

Revision ID: e7a2b35c9f81
Revises: d4e8c91f2a73
Create Date: 2026-10-07
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "e7a2b35c9f81"
down_revision: str | None = "d4e8c91f2a73"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "recommendations",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=True),
        sa.Column("canonical_product_id", sa.BigInteger(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("score", sa.Numeric(6, 4), nullable=False),
        sa.Column("source", sa.String(length=30), nullable=False),
        sa.Column("reason", sa.String(length=255), nullable=False),
        sa.Column("model_name", sa.String(length=80), nullable=False),
        sa.Column("model_version", sa.String(length=80), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "source IN ('content_based', 'collaborative', 'cold_start', 'hybrid')",
            name="ck_recommendations_source_valid",
        ),
        sa.CheckConstraint("rank >= 1", name="ck_recommendations_rank_positive"),
        sa.CheckConstraint(
            "score >= 0 AND score <= 1",
            name="ck_recommendations_score_range",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["canonical_product_id"],
            ["canonical_products.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_recommendations_user_model_rank",
        "recommendations",
        ["user_id", "model_version", "rank"],
    )
    op.create_index(
        "ix_recommendations_cold_start_rank",
        "recommendations",
        ["source", "rank"],
        postgresql_where=sa.text("user_id IS NULL"),
    )

    op.create_table(
        "product_similarities",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("source_product_id", sa.BigInteger(), nullable=False),
        sa.Column("similar_product_id", sa.BigInteger(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("score", sa.Numeric(6, 4), nullable=False),
        sa.Column("model_name", sa.String(length=80), nullable=False),
        sa.Column("model_version", sa.String(length=80), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "source_product_id <> similar_product_id",
            name="ck_product_similarities_distinct",
        ),
        sa.CheckConstraint("rank >= 1", name="ck_product_similarities_rank_positive"),
        sa.CheckConstraint(
            "score >= 0 AND score <= 1",
            name="ck_product_similarities_score_range",
        ),
        sa.ForeignKeyConstraint(
            ["source_product_id"],
            ["canonical_products.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["similar_product_id"],
            ["canonical_products.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "source_product_id",
            "similar_product_id",
            "model_version",
            name="uq_product_similarities_pair_version",
        ),
    )
    op.create_index(
        "ix_product_similarities_source_rank",
        "product_similarities",
        ["source_product_id", "model_version", "rank"],
    )


def downgrade() -> None:
    op.drop_index("ix_product_similarities_source_rank", table_name="product_similarities")
    op.drop_table("product_similarities")
    op.drop_index("ix_recommendations_cold_start_rank", table_name="recommendations")
    op.drop_index("ix_recommendations_user_model_rank", table_name="recommendations")
    op.drop_table("recommendations")
