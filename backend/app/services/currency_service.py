"""Convert foreign marketplace prices to PKR, or refuse to.

VEXTRO compares every offer in PKR. A price in another currency is
converted with the newest stored rate that is not newer than the price and
not older than MAX_RATE_AGE_DAYS. With no such rate the price is not
converted at all: no guessed or default rate is ever used.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.currency_rate import CurrencyRate

BASE_CURRENCY = "PKR"
MAX_RATE_AGE_DAYS = 7
CENT = Decimal("0.01")


@dataclass(frozen=True)
class Conversion:
    amount_pkr: Decimal
    source_amount: Decimal
    source_currency: str
    rate_to_pkr: Decimal
    rate_date: date | None
    rate_source: str

    def as_metadata(self) -> dict[str, str | None]:
        return {
            "source_currency": self.source_currency,
            "source_amount": str(self.source_amount),
            "rate_to_pkr": str(self.rate_to_pkr),
            "rate_date": self.rate_date.isoformat() if self.rate_date else None,
            "rate_source": self.rate_source,
        }


def convert_with_rate(amount: Decimal, rate_to_pkr: Decimal) -> Decimal:
    """Multiply and round to paisa, half up (2.345 -> 2.35)."""

    return (Decimal(amount) * Decimal(rate_to_pkr)).quantize(CENT, rounding=ROUND_HALF_UP)


def find_rate(session: Session, currency: str, on: date) -> CurrencyRate | None:
    """Newest rate for the currency dated on or before `on`, if still fresh."""

    rate = session.scalar(
        select(CurrencyRate)
        .where(CurrencyRate.currency == currency.upper(), CurrencyRate.effective_date <= on)
        .order_by(CurrencyRate.effective_date.desc())
        .limit(1)
    )
    if rate is None or on - rate.effective_date > timedelta(days=MAX_RATE_AGE_DAYS):
        return None
    return rate


def to_pkr(session: Session, amount: Decimal, currency: str, on: date) -> Conversion | None:
    """Return the PKR conversion, or None when no fresh rate exists."""

    currency = currency.upper()
    if currency == BASE_CURRENCY:
        return Conversion(Decimal(amount), Decimal(amount), currency, Decimal(1), None, "identity")
    rate = find_rate(session, currency, on)
    if rate is None:
        return None
    return Conversion(
        amount_pkr=convert_with_rate(amount, rate.rate_to_pkr),
        source_amount=Decimal(amount),
        source_currency=currency,
        rate_to_pkr=rate.rate_to_pkr,
        rate_date=rate.effective_date,
        rate_source=rate.source,
    )
