"""Compute price forecasts from the captured history and publish them.

For every active variant the day's price is the cheapest in-stock PKR price
among its offers. Prices are stored only when they change, so a price stands
on every day a crawl of its store confirmed it, and a listing missed for up to
three days keeps its last price.
A variant gets the longest horizon its history supports; variants with the
same horizon choose one model together (see ``price_forecasting.engine``).
Run by ``scripts/publish_price_forecasts.py`` or the optional daily job.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.canonical_product import CanonicalProduct
from app.models.category import Category
from app.models.platform import Platform
from app.models.price_history import PriceHistory
from app.models.product_listing import ProductListing
from app.models.product_variant import ProductVariant
from app.models.scrape_run import ScrapeRun
from app.schemas.price_intelligence import PriceForecastPoint, PriceForecastPublishRequest
from app.services.price_intelligence_service import publish_price_forecast

ML_ROOT = Path(__file__).resolve().parents[3] / "ml"
if str(ML_ROOT) not in sys.path:
    sys.path.insert(0, str(ML_ROOT))

from price_forecasting import engine  # noqa: E402
from price_forecasting.series import MAX_FILL_DAYS, DailySeries, build_daily_series  # noqa: E402

logger = logging.getLogger(__name__)

HORIZONS = (30, 14, 7)
MAX_STALE_DAYS = 3
CURRENCY = "PKR"
# Written by seed and demo scripts, not captured from a marketplace.
TEST_SOURCES = frozenset({"demo_seed", "model_test_seed", "manual_demo"})


def required_days(horizon: int) -> int:
    """History needed before a forecast of ``horizon`` days is published."""

    return max(28, 4 * horizon)


@dataclass
class VariantHistory:
    variant_id: int
    cheapest_current_price: Decimal | None
    series: DailySeries


@dataclass
class PublishReport:
    published: dict[int, int] = field(default_factory=dict)  # variant -> horizon
    skipped: dict[int, str] = field(default_factory=dict)  # variant -> reason
    selected_models: dict[int, str] = field(default_factory=dict)  # horizon -> model


def listing_days(
    rows: list[tuple[date, Decimal, bool, str]],
    confirmed_days: Iterable[date] = (),
) -> dict[date, tuple[float, str]]:
    """One listing's (price, source) per day, carried forward over short gaps.

    A price is stored only when it changes; a crawl that finds the same
    price records nothing new. ``confirmed_days`` are the days a crawl of
    this listing's store and category ran (up to the day the listing was
    last seen), so on those days the standing price was confirmed even
    though no row was written. Without them a price held for a month would
    look like one day of history.
    """

    by_day: dict[date, tuple[float, bool, str]] = {}
    for day, price, available, source in rows:  # oldest first; the last capture wins
        by_day[day] = (float(price), available, source)
    days = sorted(by_day)
    confirmed = sorted(set(confirmed_days))
    filled: dict[date, tuple[float, str]] = {}
    for index, day in enumerate(days):
        price, available, source = by_day[day]
        if not available:
            continue
        next_change = days[index + 1] if index + 1 < len(days) else None
        observed = [day] + [
            seen for seen in confirmed if day < seen and (next_change is None or seen < next_change)
        ]
        for seen in observed:
            stop = next_change or (seen + timedelta(days=1))
            for offset in range(min((stop - seen).days, MAX_FILL_DAYS + 1)):
                filled[seen + timedelta(days=offset)] = (price, source)
    return filled


def crawl_days(session: Session) -> dict[tuple[str, str], set[date]]:
    """Days each store's crawl of each category finished, by (platform, category)."""

    rows = session.execute(
        select(ScrapeRun.platform, ScrapeRun.category, ScrapeRun.finished_at).where(
            ScrapeRun.status.in_(("completed", "partial")),
            ScrapeRun.finished_at.is_not(None),
        )
    )
    days: dict[tuple[str, str], set[date]] = {}
    for platform, category, finished_at in rows:
        days.setdefault((platform, category or ""), set()).add(
            finished_at.astimezone(timezone.utc).date()
        )
    return days


def load_variant_histories(
    session: Session,
    *,
    include_test_data: bool = False,
    product_id: int | None = None,
) -> dict[int, VariantHistory]:
    """Daily cheapest-offer series for every active variant with PKR history."""

    query = (
        select(
            ProductVariant.id,
            ProductListing.id,
            ProductListing.current_price,
            ProductListing.currency,
            PriceHistory.captured_at,
            PriceHistory.price,
            PriceHistory.is_available,
            PriceHistory.source,
            Platform.code,
            Category.slug,
            ProductListing.last_seen_at,
        )
        .join(ProductListing, ProductListing.product_variant_id == ProductVariant.id)
        .join(PriceHistory, PriceHistory.listing_id == ProductListing.id)
        .join(CanonicalProduct, CanonicalProduct.id == ProductVariant.canonical_product_id)
        .join(Platform, Platform.id == ProductListing.platform_id)
        .join(Category, Category.id == CanonicalProduct.category_id)
        .where(
            ProductVariant.is_active.is_(True),
            CanonicalProduct.is_active.is_(True),
            PriceHistory.currency == CURRENCY,
        )
        .order_by(PriceHistory.captured_at, PriceHistory.id)
    )
    if not include_test_data:
        query = query.where(PriceHistory.source.notin_(TEST_SOURCES))
    if product_id is not None:
        query = query.where(CanonicalProduct.id == product_id)

    store_crawls = crawl_days(session)
    listings: dict[int, dict[int, list[tuple[date, Decimal, bool, str]]]] = {}
    confirmed: dict[int, set[date]] = {}
    current: dict[int, Decimal] = {}
    for (
        variant_id, listing_id, current_price, currency, captured_at, price, available, source,
        platform_code, category_slug, last_seen_at,
    ) in session.execute(query):
        day = captured_at.astimezone(timezone.utc).date()
        listings.setdefault(variant_id, {}).setdefault(listing_id, []).append((day, price, available, source))
        if listing_id not in confirmed:
            last_seen = last_seen_at.astimezone(timezone.utc).date() if last_seen_at else None
            confirmed[listing_id] = {
                seen
                for seen in store_crawls.get((platform_code, category_slug), ())
                if last_seen is not None and seen <= last_seen
            }
        if currency == CURRENCY and current_price is not None:
            current[variant_id] = min(current_price, current.get(variant_id, current_price))

    histories: dict[int, VariantHistory] = {}
    for variant_id, by_listing in listings.items():
        cheapest: dict[date, tuple[float, str]] = {}
        for listing_id, rows in by_listing.items():
            for day, (price, source) in listing_days(rows, confirmed[listing_id]).items():
                if day not in cheapest or price < cheapest[day][0]:
                    cheapest[day] = (price, source)
        series = build_daily_series(
            [(day, price, "scraper" if source not in TEST_SOURCES else source) for day, (price, source) in cheapest.items()]
        )
        if series is not None:
            histories[variant_id] = VariantHistory(variant_id, current.get(variant_id), series)
    return histories


def _money(value: float) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _metric(value: float | None, places: str = "0.01") -> Decimal | None:
    return None if value is None else Decimal(str(value)).quantize(Decimal(places), rounding=ROUND_HALF_UP)


def _limitations(batch, item, series: DailySeries, horizon: int) -> list[str]:
    chosen = item.test_metrics[item.selected_model]
    naive = item.test_metrics[engine.BASELINE]
    notes = [
        batch.selection_reason,
        (
            f"On {item.test_days} recent days the model had not seen, its average error was "
            f"Rs. {chosen['mae']:,.0f} (keeping the last price: Rs. {naive['mae']:,.0f})."
        ),
        "Sales, promotions and stock changes cannot be known in advance.",
    ]
    if item.is_baseline:
        notes.append("This forecast repeats the latest price; it does not predict a change.")
    if item.price_changes == 0:
        notes.append("The price has not changed in the captured history.")
    if item.backtest_horizon < horizon:
        notes.append(f"Accuracy was only measured up to {item.backtest_horizon} days ahead.")
    if series.filled_days:
        notes.append(f"{series.filled_days} days without a capture were filled with the previous price.")
    if series.non_scraped_days:
        notes.append(f"{series.non_scraped_days} of {len(series)} days are demo or test data, not live captures.")
    return notes


def _payload(variant_id: int, batch, item, series: DailySeries, horizon: int, generated_at: datetime):
    chosen = item.test_metrics[item.selected_model]
    _, label = engine.confidence(item, horizon)
    return PriceForecastPublishRequest(
        product_variant_id=variant_id,
        model_name=item.selected_model,
        model_version=engine.ENGINE_VERSION,
        horizon_days=horizon,
        currency=CURRENCY,
        training_observation_count=max(1, series.observed_days),
        training_started_at=datetime.combine(series.start_date, time.min, tzinfo=timezone.utc),
        training_ended_at=datetime.combine(series.end_date, time.min, tzinfo=timezone.utc),
        mae=_metric(chosen["mae"]),
        rmse=_metric(chosen["rmse"]),
        mape=_metric(chosen["mape"]),
        wape=_metric(chosen["wape"]),
        relative_mae=_metric(chosen["relative_mae"], "0.0001"),
        evaluation={
            "model_label": item.model_label,
            "is_baseline": item.is_baseline,
            "selection_reason": batch.selection_reason,
            "test_metrics": item.test_metrics,
            "validation_relative_mae": batch.validation_relative_mae,
            "backtest_window_days": item.backtest_horizon,
            "test_days": item.test_days,
            "interval_80_coverage": item.interval_coverage,
            "history_days": len(series),
            "test_data_days": series.non_scraped_days,
            "lstm_candidate": batch.lstm_used,
            "variants_in_selection": len(batch.series),
        },
        confidence=label,
        forecast=[
            PriceForecastPoint(
                forecast_date=day,
                predicted_price=_money(price),
                lower_price=_money(item.lower[index]) if item.lower else None,
                upper_price=_money(item.upper[index]) if item.upper else None,
            )
            for index, (day, price) in enumerate(zip(item.dates, item.predictions))
        ],
        limitations=_limitations(batch, item, series, horizon),
        generated_at=generated_at,
    )


def publish_forecasts(
    session: Session,
    *,
    now: datetime | None = None,
    max_horizon: int = 14,
    include_test_data: bool = False,
    product_id: int | None = None,
    dry_run: bool = False,
    lstm_dir: Path | None = None,
) -> PublishReport:
    """Forecast every eligible variant and (unless ``dry_run``) publish it."""

    generated_at = now or datetime.now(timezone.utc)
    today = generated_at.date()
    report = PublishReport()
    histories = load_variant_histories(session, include_test_data=include_test_data, product_id=product_id)

    groups: dict[int, list[VariantHistory]] = {}
    for variant_id, history in histories.items():
        series = history.series
        stale = (today - series.end_date).days
        if stale > MAX_STALE_DAYS:
            report.skipped[variant_id] = f"latest price is from {series.end_date.isoformat()} ({stale} days old)"
            continue
        horizon = next(
            (h for h in HORIZONS if h <= max_horizon and len(series) >= required_days(h)),
            None,
        )
        if horizon is None:
            report.skipped[variant_id] = (
                f"{len(series)} days of continuous history; {required_days(min(HORIZONS))} are needed"
            )
            continue
        groups.setdefault(horizon, []).append(history)

    lstm = engine.load_lstm(lstm_dir) if groups else None
    pending: list[tuple[Decimal, int, PriceForecastPublishRequest]] = []
    for horizon, members in groups.items():
        batch = engine.forecast_batch(
            {str(m.variant_id): m.series for m in members},
            horizon=horizon,
            lstm=lstm,
            start_dates={str(m.variant_id): today + timedelta(days=1) for m in members},
        )
        report.selected_models[horizon] = batch.selected_model
        for member in members:
            item = batch.series.get(str(member.variant_id))
            if item is None:
                report.skipped[member.variant_id] = batch.skipped[str(member.variant_id)]
                continue
            payload = _payload(member.variant_id, batch, item, member.series, horizon, generated_at)
            pending.append((member.cheapest_current_price or Decimal(0), member.variant_id, payload))

    # Most expensive first: the public product endpoint shows the newest row,
    # so a product's cheapest variant is the one displayed.
    for _, variant_id, payload in sorted(pending, key=lambda entry: (-entry[0], entry[1])):
        if not dry_run:
            try:
                if publish_price_forecast(session, payload) is None:
                    report.skipped[variant_id] = "variant is no longer active"
                    continue
            except ValueError as error:
                report.skipped[variant_id] = str(error)
                continue
        report.published[variant_id] = payload.horizon_days

    logger.info(
        "price_forecasts.run published=%s skipped=%s dry_run=%s models=%s",
        len(report.published),
        len(report.skipped),
        dry_run,
        report.selected_models,
    )
    return report
