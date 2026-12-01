from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.canonical_product import CanonicalProduct
    from app.models.user import User


class ConsumerWatchlistItem(Base):
    """A product saved by a consumer for later review."""

    __tablename__ = "consumer_watchlist_items"

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "canonical_product_id",
            name="uq_consumer_watchlist_user_product",
        ),
        Index(
            "ix_consumer_watchlist_user_created",
            "user_id",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger,
        Identity(),
        primary_key=True,
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    canonical_product_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("canonical_products.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    user: Mapped["User"] = relationship()
    product: Mapped["CanonicalProduct"] = relationship()
