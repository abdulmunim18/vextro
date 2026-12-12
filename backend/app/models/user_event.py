"""What a signed-in consumer viewed, compared, opened or searched (module 6.6)."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

EVENT_TYPES = ("product_view", "search", "compare", "outbound_click")


class UserEvent(Base):
    """One shopping action, used only to rank that account's recommendations."""

    __tablename__ = "user_events"

    __table_args__ = (
        CheckConstraint(
            "event_type IN ('product_view', 'search', 'compare', 'outbound_click')",
            name="ck_user_events_type",
        ),
        CheckConstraint(
            "(event_type = 'search' AND search_query IS NOT NULL AND canonical_product_id IS NULL) "
            "OR (event_type <> 'search' AND canonical_product_id IS NOT NULL AND search_query IS NULL)",
            name="ck_user_events_target",
        ),
        Index("ix_user_events_user_created", "user_id", "created_at"),
        Index("ix_user_events_created", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(20), nullable=False)
    canonical_product_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("canonical_products.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    search_query: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
