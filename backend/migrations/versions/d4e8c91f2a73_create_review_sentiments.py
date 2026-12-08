"""create review sentiments

Revision ID: d4e8c91f2a73
Revises: c72fd91e6a31
Create Date: 2026-10-01
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "d4e8c91f2a73"
down_revision: str | None = "b3d7f20a6c81"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "review_sentiments",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("raw_review_id", sa.BigInteger(), nullable=False),
        sa.Column("product_listing_id", sa.BigInteger(), nullable=False),
        sa.Column("analysis_version", sa.String(length=50), nullable=False),
        sa.Column("overall_sentiment", sa.String(length=10), nullable=False),
        sa.Column("positive_score", sa.Numeric(5, 4), nullable=False),
        sa.Column("neutral_score", sa.Numeric(5, 4), nullable=False),
        sa.Column("negative_score", sa.Numeric(5, 4), nullable=False),
        sa.Column("compound_score", sa.Numeric(6, 4), nullable=False),
        sa.Column("aspect_scores", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("language", sa.String(length=10), server_default="en", nullable=False),
        sa.Column("model_name", sa.String(length=80), nullable=False),
        sa.Column("model_version", sa.String(length=80), nullable=False),
        sa.Column("analyzed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "overall_sentiment IN ('positive', 'neutral', 'negative')",
            name="ck_review_sentiments_overall_valid",
        ),
        sa.CheckConstraint(
            "positive_score >= 0 AND positive_score <= 1",
            name="ck_review_sentiments_positive_range",
        ),
        sa.CheckConstraint(
            "neutral_score >= 0 AND neutral_score <= 1",
            name="ck_review_sentiments_neutral_range",
        ),
        sa.CheckConstraint(
            "negative_score >= 0 AND negative_score <= 1",
            name="ck_review_sentiments_negative_range",
        ),
        sa.CheckConstraint(
            "compound_score >= -1 AND compound_score <= 1",
            name="ck_review_sentiments_compound_range",
        ),
        sa.ForeignKeyConstraint(["raw_review_id"], ["raw_reviews.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_listing_id"], ["product_listings.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("raw_review_id", "analysis_version", name="uq_review_sentiments_review_version"),
    )
    op.create_index(
        "ix_review_sentiments_listing_version",
        "review_sentiments",
        ["product_listing_id", "analysis_version"],
    )


def downgrade() -> None:
    op.drop_index("ix_review_sentiments_listing_version", table_name="review_sentiments")
    op.drop_table("review_sentiments")
