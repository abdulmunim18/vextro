# Currency layer

All offers in VEXTRO are compared in PKR. Today every store sends PKR; this
layer lets a store in another currency join without breaking comparisons.

## How it works

- `currency_rates` holds one row per currency and date: how many PKR one unit
  was worth, and where that figure came from.
- `app/services/currency_service.py` converts with the newest rate dated on or
  before the capture date. Rounding is to the paisa, half up.
- A rate is used for at most 7 days (`MAX_RATE_AGE_DAYS`). With no rate, or
  only an older one, the price is **not** converted and the capture is rejected
  with 422. VEXTRO never falls back to a guessed or built-in rate.
- An accepted foreign capture is stored in PKR, so search, the lowest price,
  price history and alerts all keep working unchanged. The original amount,
  currency, rate, rate date and source are kept in
  `product_listings.raw_payload.currency_conversion`.

## Entering a rate

Rates are entered by a person from a named source, for example the State Bank
of Pakistan's daily sheet. Run from `backend/`:

    python -m scripts.set_currency_rate USD 280.25 --source "SBP weighted average" --date 2026-12-03
    python -m scripts.set_currency_rate --list

Running it again for the same currency and date updates that row.

## Limits

- No user-facing PKR/USD display switch yet; the backend layer comes first.
- Rates are not fetched automatically.

Tests: `backend/tests/test_currency.py` (conversion, rounding, missing, future
and stale rates, ingestion accepted and rejected).
