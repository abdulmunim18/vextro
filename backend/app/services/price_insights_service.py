"""Best-value score for each offer and unusual price moves, per variant.

Offers are only compared with other offers of the same variant (same memory
and storage). The score is ``price_forecasting.best_value``: where the price
sits in the variant's history, against the other shops, and against the
published forecast when there is one. Anomalies are unusual day-to-day moves
of the variant's cheapest captured price.
"""

from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.product_variant import ProductVariant
from app.repositories.price_intelligence_repository import (
    get_active_variant_forecast,
    get_product_for_price_history,
    list_product_price_history,
)
from app.schemas.price_intelligence import (
    OfferValueResponse,
    ProductPriceInsightsResponse,
    VariantAnomalyResponse,
)

ML_ROOT = Path(__file__).resolve().parents[3] / "ml"
if str(ML_ROOT) not in sys.path:
    sys.path.insert(0, str(ML_ROOT))

from price_forecasting.anomaly import detect_price_anomalies  # noqa: E402
from price_forecasting.best_value import FACTOR_DEFINITIONS, score_best_value  # noqa: E402

CURRENCY = "PKR"
ANOMALY_WINDOW_DAYS = 90
MAX_ANOMALIES = 10
MIN_HISTORY_DAYS = 7


def _variant_label(variant: ProductVariant | None) -> str | None:
    if variant is None:
        return None
    parts = []
    if variant.ram_gb:
        parts.append(f"{variant.ram_gb} GB RAM")
    if variant.storage_gb:
        parts.append(f"{variant.storage_gb} GB")
    if variant.color:
        parts.append(variant.color)
    return ", ".join(parts) or None


def _money(value: float | Decimal) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def get_product_price_insights(
    database_session: Session,
    product_id: int,
    *,
    now: datetime | None = None,
) -> ProductPriceInsightsResponse | None:
    """Offer value scores and recent anomalies, or None for an unknown product."""

    product = get_product_for_price_history(database_session, product_id)
    if product is None:
        return None
    generated_at = now or datetime.now(timezone.utc)
    today = generated_at.date()

    records_by_variant: dict[int, list] = {}
    for record in list_product_price_history(database_session, product_id):
        records_by_variant.setdefault(record.listing.product_variant_id, []).append(record)
    variants = {
        variant.id: variant
        for variant in database_session.scalars(
            select(ProductVariant).where(ProductVariant.id.in_(records_by_variant or [0]))
        )
    }

    offers: list[OfferValueResponse] = []
    anomalies: list[VariantAnomalyResponse] = []
    compared = False
    unscored = 0
    for variant_id, records in records_by_variant.items():
        label = _variant_label(variants.get(variant_id))
        cheapest_by_day: dict[date, float] = {}
        for record in records:
            for point in record.points:
                if point.currency != CURRENCY or not point.is_available:
                    continue
                day = point.captured_at.astimezone(timezone.utc).date()
                price = float(point.price)
                cheapest_by_day[day] = min(price, cheapest_by_day.get(day, price))
        live = [
            record
            for record in records
            if record.listing.is_available
            and record.listing.currency == CURRENCY
            and record.listing.current_price > 0
        ]
        history = list(cheapest_by_day.values())

        forecast = get_active_variant_forecast(database_session, variant_id)
        forecast_prices = None
        if forecast is not None:
            future = [
                float(point["predicted_price"])
                for point in forecast.forecast_points
                if date.fromisoformat(str(point["forecast_date"])) >= today
            ]
            forecast_prices = future or None

        for record in live:
            current = float(record.listing.current_price)
            competitors = [float(other.listing.current_price) for other in live if other is not record]
            if not competitors and len(history) < MIN_HISTORY_DAYS:
                unscored += 1  # nothing to compare this price with
                continue
            compared = compared or bool(competitors)
            result = score_best_value(
                current,
                history or [current],
                forecast_prices,
                competitor_prices=competitors or None,
                currency=CURRENCY,
            )
            offers.append(
                OfferValueResponse(
                    listing_id=record.listing.id,
                    product_variant_id=variant_id,
                    variant_label=label,
                    platform_name=record.platform_name,
                    seller_name=record.seller_name,
                    product_url=record.listing.product_url,
                    current_price=_money(current),
                    score=round(float(result["best_value_score"]), 1),
                    factors={name: round(float(value), 4) for name, value in result["factors"].items()},
                    history_days=len(history),
                    competitor_count=len(competitors),
                    uses_forecast=forecast_prices is not None,
                )
            )

        if len(cheapest_by_day) >= 8:
            report = detect_price_anomalies(
                [{"date": day, "price": price} for day, price in cheapest_by_day.items()]
            )
            for point in report["anomalies"]:
                observed = date.fromisoformat(str(point["date"]))
                if observed < today - timedelta(days=ANOMALY_WINDOW_DAYS):
                    continue
                anomalies.append(
                    VariantAnomalyResponse(
                        product_variant_id=variant_id,
                        variant_label=label,
                        observed_date=observed,
                        price=_money(point["price"]),
                        percent_change=_money(point["percent_change"]),
                        labels=list(point["labels"]),
                    )
                )

    offers.sort(key=lambda offer: (-offer.score, offer.current_price, offer.listing_id))
    anomalies.sort(key=lambda anomaly: anomaly.observed_date, reverse=True)
    limitations = [
        "The score compares prices only. It does not judge seller reliability, warranty or condition.",
    ]
    if offers and not compared:
        limitations.append("Only one live offer per variant, so there is no shop-to-shop comparison.")
    if offers and max(offer.history_days for offer in offers) < 14:
        limitations.append("Fewer than 14 days of prices are stored, so 'versus history' is weak evidence.")
    if unscored:
        limitations.append(
            f"{unscored} offer(s) not scored: no other shop sells that variant and fewer than "
            f"{MIN_HISTORY_DAYS} days of its price are stored."
        )
    if not offers:
        limitations = limitations[-1:] if unscored else ["No in-stock PKR offer is stored for this product."]

    return ProductPriceInsightsResponse(
        status="available" if offers else "insufficient_data",
        product_id=product.id,
        product_name=product.name,
        offers=offers,
        anomalies=anomalies[:MAX_ANOMALIES],
        factor_definitions={
            name: FACTOR_DEFINITIONS[name]
            for name in FACTOR_DEFINITIONS
            if any(name in offer.factors for offer in offers)
        },
        limitations=limitations,
        generated_at=generated_at,
    )
