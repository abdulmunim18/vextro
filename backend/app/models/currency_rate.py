"""Exchange rates used to compare foreign prices in PKR."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Identity,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class CurrencyRate(Base):
    """How many PKR one unit of a currency was worth on a date."""

    __tablename__ = "currency_rates"

    __table_args__ = (
        CheckConstraint("rate_to_pkr > 0", name="ck_currency_rates_rate_positive"),
        CheckConstraint("char_length(currency) = 3", name="ck_currency_rates_currency_length"),
        UniqueConstraint("currency", "effective_date", name="uq_currency_rates_currency_date"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    rate_to_pkr: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
