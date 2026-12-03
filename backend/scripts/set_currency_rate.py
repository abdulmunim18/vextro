"""Store an exchange rate so prices in that currency can be compared in PKR.

The rate is entered by a person from a named source (for example the State
Bank of Pakistan's daily rate sheet); VEXTRO never guesses one. A rate is
used for prices up to 7 days after its date.

Run from backend/:

    python -m scripts.set_currency_rate USD 280.25 --source "SBP weighted average" --date 2026-12-03
    python -m scripts.set_currency_rate --list
"""

from __future__ import annotations

import argparse
from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.currency_rate import CurrencyRate


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("currency", nargs="?", help="three-letter code, e.g. USD")
    parser.add_argument("rate", nargs="?", help="PKR for one unit, e.g. 280.25")
    parser.add_argument("--source", help="where the rate was read from")
    parser.add_argument("--date", type=date.fromisoformat, default=date.today(), help="YYYY-MM-DD, default today")
    parser.add_argument("--list", action="store_true", help="show stored rates")
    args = parser.parse_args()

    with SessionLocal() as session:
        if args.list:
            for rate in session.scalars(
                select(CurrencyRate).order_by(CurrencyRate.currency, CurrencyRate.effective_date.desc())
            ):
                print(f"{rate.currency} {rate.effective_date} {rate.rate_to_pkr} PKR ({rate.source})")
            return

        if not (args.currency and args.rate and args.source):
            parser.error("currency, rate and --source are required")
        currency = args.currency.upper()
        if len(currency) != 3 or not currency.isalpha() or currency == "PKR":
            parser.error("currency must be a three-letter code other than PKR")
        try:
            value = Decimal(args.rate)
        except InvalidOperation:
            parser.error("rate must be a number")
        if value <= 0:
            parser.error("rate must be above zero")

        existing = session.scalar(
            select(CurrencyRate).where(CurrencyRate.currency == currency, CurrencyRate.effective_date == args.date)
        )
        if existing:
            existing.rate_to_pkr, existing.source = value, args.source
        else:
            session.add(CurrencyRate(currency=currency, rate_to_pkr=value, source=args.source, effective_date=args.date))
        session.commit()
        print(f"{'updated' if existing else 'stored'}: 1 {currency} = {value} PKR on {args.date} ({args.source})")


if __name__ == "__main__":
    main()
