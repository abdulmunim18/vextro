"""Module 6.4: forecasts from stored history, the public API and best value."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.scheduler import shutdown_notification_scheduler, start_notification_scheduler
from app.models.brand import Brand
from app.models.canonical_product import CanonicalProduct
from app.models.category import Category
from app.models.platform import Platform
from app.models.price_forecast import PriceForecast
from app.models.price_history import PriceHistory
from app.models.product_listing import ProductListing
from app.models.product_variant import ProductVariant
from app.services.price_forecast_publisher import listing_days, publish_forecasts
from app.services.price_intelligence_service import get_product_price_forecast_response


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:10]}"


def _product(session: Session, *, variants: int = 1, offers: int = 2) -> tuple[CanonicalProduct, list[list[ProductListing]]]:
    category = Category(name=_unique("Forecast Category"), slug=_unique("forecast-category"), is_active=True)
    brand = Brand(name=_unique("Forecast Brand"), slug=_unique("forecast-brand"), is_active=True)
    platforms = [
        Platform(name=_unique("Shop"), code=_unique("shop"), base_url="https://example.com", is_active=True)
        for _ in range(offers)
    ]
    session.add_all([category, brand, *platforms])
    session.flush()
    product = CanonicalProduct(
        category_id=category.id,
        brand_id=brand.id,
        name=_unique("Forecast Phone"),
        slug=_unique("forecast-phone"),
        model=_unique("FP"),
        is_active=True,
    )
    session.add(product)
    session.flush()
    listings: list[list[ProductListing]] = []
    for index in range(variants):
        variant = ProductVariant(
            canonical_product_id=product.id, ram_gb=8, storage_gb=128 * (index + 1), condition="new", is_active=True
        )
        session.add(variant)
        session.flush()
        rows = []
        for platform in platforms:
            listing = ProductListing(
                platform_id=platform.id,
                product_variant_id=variant.id,
                external_id=_unique("listing"),
                title="Forecast Phone",
                product_url="https://example.com/p",
                current_price=Decimal("50000"),
                currency="PKR",
                is_available=True,
            )
            session.add(listing)
            rows.append(listing)
        session.flush()
        listings.append(rows)
    session.commit()
    return product, listings


def _history(session: Session, listing: ProductListing, prices: list[float], *, end: date, source: str = "scraper"):
    start = end - timedelta(days=len(prices) - 1)
    for offset, price in enumerate(prices):
        session.add(
            PriceHistory(
                listing_id=listing.id,
                price=Decimal(str(round(price, 2))),
                currency="PKR",
                is_available=True,
                source=source,
                captured_at=datetime.combine(start + timedelta(days=offset), time(12), tzinfo=timezone.utc),
            )
        )
    listing.current_price = Decimal(str(round(prices[-1], 2)))
    session.commit()


def test_listing_days_fill_three_days_and_stop_when_out_of_stock() -> None:
    day = date(2026, 1, 1)
    filled = listing_days(
        [
            (day, Decimal("100"), True, "scraper"),
            (day + timedelta(days=10), Decimal("90"), False, "scraper"),
            (day + timedelta(days=12), Decimal("95"), True, "scraper"),
        ]
    )
    assert sorted(filled) == [day + timedelta(days=i) for i in (0, 1, 2, 3, 12)]
    assert filled[day + timedelta(days=3)][0] == 100


def test_a_price_confirmed_by_later_crawls_counts_on_each_crawl_day() -> None:
    """Unchanged prices write no row; the store's crawl days confirm them."""

    day = date(2026, 1, 1)
    rows = [
        (day, Decimal("100"), True, "scraper"),
        (day + timedelta(days=20), Decimal("90"), True, "scraper"),
    ]
    crawls = [day + timedelta(days=i) for i in range(1, 25)]

    filled = listing_days(rows, crawls)

    # Every day up to the last crawl, and no further.
    assert sorted(filled) == [day + timedelta(days=i) for i in range(0, 25)]
    assert filled[day + timedelta(days=19)][0] == 100
    assert filled[day + timedelta(days=20)][0] == 90
    # Without crawl days only the usual three-day carry applies.
    assert sorted(listing_days(rows)) == [day + timedelta(days=i) for i in (0, 1, 2, 3, 20)]


def test_publish_and_read_a_forecast_computed_from_stored_prices(
    client: TestClient, database_session: Session, tmp_path
) -> None:
    now = datetime.now(timezone.utc)
    product, [(cheap, other)] = _product(database_session)
    falling = [60000 - 100 * i for i in range(60)]
    _history(database_session, cheap, falling, end=now.date())
    _history(database_session, other, [p + 2000 for p in falling], end=now.date())

    report = publish_forecasts(database_session, now=now, product_id=product.id, lstm_dir=tmp_path)

    assert list(report.published.values()) == [14]
    assert report.selected_models[14] != "naive"
    payload = client.get(f"/api/v1/products/{product.id}/forecast").json()
    assert payload["status"] == "available"
    assert payload["model_version"] == "price-engine-v2"
    assert len(payload["forecast"]) == 14
    assert payload["forecast"][0]["forecast_date"] == (now.date() + timedelta(days=1)).isoformat()
    # The cheaper offer defines the day's price, and the fall continues.
    assert float(payload["forecast"][0]["predicted_price"]) == 54000
    assert float(payload["forecast"][-1]["predicted_price"]) == 52700
    assert float(payload["forecast"][0]["lower_price"]) <= 54000 <= float(payload["forecast"][0]["upper_price"])
    assert float(payload["relative_mae"]) < 0.1
    assert payload["wape"] is not None
    comparison = payload["evaluation"]["test_metrics"]
    assert comparison[payload["model_name"]]["mae"] < comparison["naive"]["mae"]
    assert payload["evaluation"]["test_data_days"] == 0


def test_stale_short_and_test_only_histories_are_not_published(database_session: Session, tmp_path) -> None:
    now = datetime.now(timezone.utc)
    stale, [(stale_listing, _)] = _product(database_session)
    _history(database_session, stale_listing, [100.0] * 60, end=now.date() - timedelta(days=10))
    short, [(short_listing, _)] = _product(database_session)
    _history(database_session, short_listing, [100.0] * 20, end=now.date())
    seeded, [(seeded_listing, _)] = _product(database_session)
    _history(database_session, seeded_listing, [100.0 + i for i in range(60)], end=now.date(), source="demo_seed")

    for product, expected in ((stale, "days old"), (short, "20 days")):
        report = publish_forecasts(database_session, now=now, product_id=product.id, lstm_dir=tmp_path)
        assert not report.published
        assert expected in next(iter(report.skipped.values()))

    assert not publish_forecasts(database_session, now=now, product_id=seeded.id, lstm_dir=tmp_path).published
    report = publish_forecasts(
        database_session, now=now, product_id=seeded.id, include_test_data=True, lstm_dir=tmp_path
    )
    assert report.published
    stored = database_session.query(PriceForecast).filter_by(is_active=True).order_by(PriceForecast.id.desc()).first()
    assert any("demo or test data" in note for note in stored.limitations)


def test_a_forecast_whose_days_have_passed_is_not_shown(database_session: Session, tmp_path) -> None:
    now = datetime.now(timezone.utc)
    product, [(listing, _)] = _product(database_session)
    _history(database_session, listing, [100.0] * 40, end=now.date())
    assert publish_forecasts(database_session, now=now, product_id=product.id, lstm_dir=tmp_path).published

    later = now.date() + timedelta(days=30)
    response = get_product_price_forecast_response(database_session, product.id, today=later)

    assert response.status == "insufficient_data"
    assert "expired" in response.limitations[0]
    assert response.forecast == []


def test_a_missing_forecast_says_how_much_history_exists(database_session: Session) -> None:
    product, [(listing, _)] = _product(database_session)
    response = get_product_price_forecast_response(database_session, product.id)
    assert response.limitations[0] == "No prices have been recorded for this product yet."

    end = datetime.now(timezone.utc).date()
    _history(database_session, listing, [100.0] * 9, end=end)
    response = get_product_price_forecast_response(database_session, product.id)

    assert response.status == "insufficient_data"
    assert response.limitations[0].startswith("Prices for this product were recorded on 9 days since ")
    assert "28 days of daily prices" in response.limitations[0]
    assert "No validated forecast" in response.limitations[1]


def test_best_value_ranks_offers_of_the_same_variant_and_reports_drops(
    client: TestClient, database_session: Session
) -> None:
    now = datetime.now(timezone.utc)
    product, [(cheap, dear), (big_a, big_b)] = _product(database_session, variants=2)
    big_b.is_available = False  # the 256 GB variant has a single live offer
    database_session.commit()
    steady = [50000.0] * 30
    _history(database_session, cheap, steady + [39000.0], end=now.date())
    _history(database_session, dear, [52000.0] * 31, end=now.date())
    _history(database_session, big_a, [80000.0] * 31, end=now.date())

    response = client.get(f"/api/v1/products/{product.id}/price-insights")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "available"
    by_listing = {offer["listing_id"]: offer for offer in payload["offers"]}
    assert by_listing[cheap.id]["score"] > by_listing[dear.id]["score"]
    assert by_listing[cheap.id]["competitor_count"] == 1
    assert "competitor_position" not in by_listing[big_a.id]["factors"]
    [drop] = [a for a in payload["anomalies"] if a["observed_date"] == now.date().isoformat()]
    assert "sudden_discount_candidate" in drop["labels"]
    assert client.get("/api/v1/products/999999999/price-insights").status_code == 404


def test_the_daily_forecast_job_is_scheduled_only_when_enabled() -> None:
    # The scheduler is a process-wide singleton. An earlier test that ran the
    # app lifespan may have left one running with other jobs, so start clean.
    shutdown_notification_scheduler()

    off = Settings(digest_scheduler_enabled=False, price_forecast_scheduler_enabled=False)
    assert start_notification_scheduler(off) is None

    on = Settings(digest_scheduler_enabled=False, price_forecast_scheduler_enabled=True, price_forecast_hour=3)
    scheduler = start_notification_scheduler(on)
    try:
        [job] = scheduler.get_jobs()
        assert job.id == "vextro-price-forecasts"
        assert job.args == (14,)
        assert job.next_run_time.hour == 3
    finally:
        shutdown_notification_scheduler()
