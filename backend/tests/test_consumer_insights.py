"""Tests for the consumer workspace APIs and the product search changes."""

from collections.abc import Generator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.canonical_product import CanonicalProduct
from app.models.platform import Platform
from app.models.price_history import PriceHistory
from app.models.product_listing import ProductListing
from tests.notification_factories import create_listing
from tests.test_sales_imports import register_and_login


CONSUMER_ENDPOINTS = (
    "dashboard",
    "price-drops",
    "tracked-products",
    "price-alerts",
)


@dataclass
class Shopper:
    """A consumer, and a product that fell from 120 to 100 two days ago."""

    headers: dict[str, str]
    product: CanonicalProduct
    listing: ProductListing
    platform: Platform


def add_price(
    session: Session,
    listing: ProductListing,
    price: str,
    days_ago: float,
    *,
    is_available: bool = True,
) -> None:
    session.add(
        PriceHistory(
            listing_id=listing.id,
            price=Decimal(price),
            currency="PKR",
            is_available=is_available,
            captured_at=datetime.now(timezone.utc) - timedelta(days=days_ago),
        )
    )


def add_offer(
    session: Session,
    shopper: Shopper,
    price: str,
    *,
    is_available: bool = True,
    platform_id: int | None = None,
) -> ProductListing:
    listing = ProductListing(
        platform_id=platform_id or shopper.platform.id,
        product_variant_id=shopper.listing.product_variant_id,
        external_id=f"offer-{uuid4().hex}",
        title="Another offer",
        product_url="https://example.com/another-offer",
        current_price=Decimal(price),
        currency="PKR",
        is_available=is_available,
    )
    session.add(listing)
    session.flush()

    return listing


@pytest.fixture
def shopper(
    client: TestClient,
    database_session: Session,
) -> Generator[Shopper, None, None]:
    headers = register_and_login(
        client,
        account_type="consumer",
        prefix="insights",
    )
    product, listing, platform = create_listing(
        database_session,
        current_price=Decimal("100"),
    )
    product.name = f"Insight Phone {uuid4().hex[:8]}"
    add_price(database_session, listing, "120", 20)
    add_price(database_session, listing, "100", 2)
    database_session.commit()

    yield Shopper(headers, product, listing, platform)

    # Market figures cover every listing, so later tests must not see it.
    platform.is_active = False
    database_session.commit()


def get(
    client: TestClient,
    path: str,
    headers: dict[str, str] | None = None,
    **params: object,
) -> dict:
    response = client.get(f"/api/v1/{path}", headers=headers, params=params)
    assert response.status_code == 200, response.text

    return response.json()


def save(client: TestClient, shopper: Shopper) -> None:
    response = client.post(
        f"/api/v1/watchlist/{shopper.product.id}",
        headers=shopper.headers,
    )
    assert response.status_code in (200, 201), response.text


def create_alert(
    client: TestClient,
    shopper: Shopper,
    **payload: object,
) -> int:
    response = client.post(
        "/api/v1/price-alerts",
        headers=shopper.headers,
        json={"currency": "PKR", **payload},
    )
    assert response.status_code == 201, response.text

    return int(response.json()["id"])


# -- Access and empty accounts ----------------------------------------------


@pytest.mark.parametrize("path", CONSUMER_ENDPOINTS)
def test_consumer_endpoints_require_a_consumer(
    client: TestClient,
    path: str,
) -> None:
    sme = register_and_login(client, account_type="sme", prefix="insights")

    assert client.get(f"/api/v1/consumer/{path}").status_code == 401
    assert (
        client.get(f"/api/v1/consumer/{path}", headers=sme).status_code == 403
    )


def test_a_new_consumer_sees_no_invented_values(client: TestClient) -> None:
    headers = register_and_login(
        client,
        account_type="consumer",
        prefix="insights-empty",
    )
    dashboard = get(client, "consumer/dashboard", headers)

    for metric in dashboard["metrics"].values():
        assert metric["value"] == 0
        assert metric["change_percentage"] is None

    assert get(client, "consumer/tracked-products", headers)["items"] == []
    assert get(client, "consumer/price-alerts", headers)["items"] == []
    # With nothing tracked, the list must not fall back to the whole market.
    assert get(client, "consumer/price-drops", headers)["items"] == []


def test_one_consumer_cannot_see_another_consumers_data(
    client: TestClient,
    shopper: Shopper,
) -> None:
    save(client, shopper)
    create_alert(
        client,
        shopper,
        canonical_product_id=shopper.product.id,
        target_price=90,
    )
    other = register_and_login(
        client,
        account_type="consumer",
        prefix="insights-other",
    )

    assert get(client, "consumer/tracked-products", other)["total"] == 0
    assert get(client, "consumer/price-alerts", other)["total"] == 0


def test_invalid_dates_are_rejected(
    client: TestClient,
    shopper: Shopper,
) -> None:
    today = datetime.now(settings.digest_zoneinfo).date()

    for path in (
        "consumer/dashboard",
        f"products/{shopper.product.id}/price-trend",
    ):
        response = client.get(
            f"/api/v1/{path}",
            headers=shopper.headers,
            params={"end_date": today + timedelta(days=1)},
        )
        assert response.status_code == 422


# -- Dashboard and tracked products -----------------------------------------


def test_dashboard_counts_tracking_alerts_and_drops(
    client: TestClient,
    shopper: Shopper,
) -> None:
    save(client, shopper)
    create_alert(
        client,
        shopper,
        canonical_product_id=shopper.product.id,
        target_price=90,
    )

    metrics = get(client, "consumer/dashboard", shopper.headers)["metrics"]

    # Saved and alerted, but still one product.
    assert metrics["tracked_products"]["value"] == 1
    assert metrics["tracked_products"]["previous_value"] == 0
    assert metrics["active_alerts"]["value"] == 1
    assert metrics["price_drops"]["value"] == 1
    assert len(metrics["price_drops"]["trend"]) == 7
    assert (
        sum(
            Decimal(point["value"])
            for point in metrics["price_drops"]["trend"]
        )
        == 1
    )


def test_tracked_products_show_the_lowest_price_in_stock(
    client: TestClient,
    database_session: Session,
    shopper: Shopper,
) -> None:
    add_offer(database_session, shopper, "50", is_available=False)
    database_session.commit()
    save(client, shopper)

    item = get(client, "consumer/tracked-products", shopper.headers)["items"][
        0
    ]

    assert Decimal(item["lowest_price"]) == 100
    assert item["platform"] == shopper.platform.name
    assert item["available_offers"] == 1
    assert Decimal(item["change_percentage"]) == Decimal("-16.7")
    assert item["is_watchlisted"] is True
    assert item["active_alerts"] == 0
    assert Decimal(item["trend"][0]["value"]) == 120
    assert Decimal(item["trend"][-1]["value"]) == 100


def test_a_paused_alert_does_not_keep_a_product_tracked(
    client: TestClient,
    shopper: Shopper,
) -> None:
    alert_id = create_alert(
        client,
        shopper,
        listing_id=shopper.listing.id,
        target_price=90,
    )
    # A listing alert tracks the product it belongs to.
    tracked = get(client, "consumer/tracked-products", shopper.headers)
    assert tracked["items"][0]["product"]["id"] == shopper.product.id

    client.delete(
        f"/api/v1/price-alerts/{alert_id}",
        headers=shopper.headers,
    )

    tracked = get(client, "consumer/tracked-products", shopper.headers)
    dashboard = get(client, "consumer/dashboard", shopper.headers)
    assert tracked["total"] == 0
    assert dashboard["metrics"]["active_alerts"]["value"] == 0
    assert dashboard["paused_alerts"] == 1


# -- Price drops ------------------------------------------------------------


def test_the_same_drop_on_several_offers_is_counted_once(
    client: TestClient,
    database_session: Session,
    shopper: Shopper,
) -> None:
    twin = add_offer(database_session, shopper, "100")
    add_price(database_session, twin, "120", 20)
    add_price(database_session, twin, "100", 2)
    database_session.commit()
    save(client, shopper)

    drops = get(client, "consumer/price-drops", shopper.headers)
    dashboard = get(client, "consumer/dashboard", shopper.headers)

    assert drops["total"] == 1
    assert drops["items"][0]["offers"] == 2
    assert Decimal(drops["items"][0]["old_price"]) == 120
    assert Decimal(drops["items"][0]["drop_percentage"]) == Decimal("16.7")
    assert drops["items"][0]["is_current"] is True
    assert dashboard["metrics"]["price_drops"]["value"] == 1


def test_a_drop_that_was_later_reversed_is_not_current(
    client: TestClient,
    database_session: Session,
    shopper: Shopper,
) -> None:
    listing = database_session.get(ProductListing, shopper.listing.id)
    listing.current_price = Decimal("130")
    add_price(database_session, listing, "130", 1)
    database_session.commit()
    save(client, shopper)

    drops = get(client, "consumer/price-drops", shopper.headers)

    assert drops["total"] == 1
    assert drops["items"][0]["is_current"] is False


def test_a_drop_from_a_sold_out_price_is_not_counted(
    client: TestClient,
    database_session: Session,
    shopper: Shopper,
) -> None:
    restocked = add_offer(database_session, shopper, "80")
    add_price(database_session, restocked, "150", 20, is_available=False)
    add_price(database_session, restocked, "80", 1)
    database_session.commit()
    save(client, shopper)

    drops = get(client, "consumer/price-drops", shopper.headers)

    assert drops["total"] == 1
    assert Decimal(drops["items"][0]["old_price"]) == 120


def test_market_drops_include_products_that_are_not_tracked(
    client: TestClient,
    shopper: Shopper,
) -> None:
    market = get(
        client,
        "consumer/price-drops",
        shopper.headers,
        scope="market",
        platforms=[shopper.platform.code],
    )

    assert [item["product"]["id"] for item in market["items"]] == [
        shopper.product.id
    ]
    assert (
        get(client, "consumer/price-drops", shopper.headers)["total"] == 0
    )


# -- Alerts -----------------------------------------------------------------


def test_alerts_include_the_product_and_the_current_price(
    client: TestClient,
    database_session: Session,
    shopper: Shopper,
) -> None:
    add_offer(database_session, shopper, "60", is_available=False)
    dearer = add_offer(database_session, shopper, "150")
    database_session.commit()
    create_alert(
        client,
        shopper,
        canonical_product_id=shopper.product.id,
        target_price=80,
    )
    create_alert(client, shopper, listing_id=dearer.id, target_price=100)

    alerts = {
        item["target_type"]: item
        for item in get(client, "consumer/price-alerts", shopper.headers)[
            "items"
        ]
    }

    # A product alert uses the cheapest offer in stock, not the sold-out 60.
    assert Decimal(alerts["product"]["current_price"]) == 100
    assert Decimal(alerts["product"]["gap_percentage"]) == 25
    # A listing alert uses only its own listing.
    assert Decimal(alerts["listing"]["current_price"]) == 150
    assert alerts["listing"]["product"]["name"] == shopper.product.name
    assert alerts["listing"]["listing_title"] == "Another offer"


# -- Price trend and marketplaces -------------------------------------------


def test_price_trend_is_public_and_follows_the_lowest_price(
    client: TestClient,
    shopper: Shopper,
) -> None:
    trend = get(client, f"products/{shopper.product.id}/price-trend")
    code = shopper.platform.code
    today = datetime.now(settings.digest_zoneinfo).date()

    assert [item["code"] for item in trend["platforms"]] == [code]
    assert len(trend["points"]) == 7
    assert Decimal(trend["points"][0]["prices"][code]) == 120
    assert Decimal(trend["points"][-1]["lowest"]) == 100
    assert Decimal(trend["current"]["price"]) == 100
    assert Decimal(trend["week_change_percentage"]) == Decimal("-16.7")
    assert Decimal(trend["lowest"]["price"]) == 100
    # The low was reached more than once, so the latest day is reported.
    assert trend["lowest"]["day"] == today.isoformat()
    assert Decimal(trend["highest"]["price"]) == 120
    assert Decimal(trend["change_amount"]) == -20
    assert trend["history_start"] is not None


def test_price_trend_leaves_gaps_before_history_and_out_of_stock(
    client: TestClient,
    database_session: Session,
    shopper: Shopper,
) -> None:
    today = datetime.now(settings.digest_zoneinfo).date()
    add_price(
        database_session,
        shopper.listing,
        "120",
        10,
        is_available=False,
    )
    database_session.commit()

    points = get(
        client,
        f"products/{shopper.product.id}/price-trend",
        start_date=today - timedelta(days=29),
    )["points"]
    values = [point["lowest"] for point in points]

    assert values[0] is None
    assert values[15] is not None
    # Out of stock from day 10 until the price returned on day 2.
    assert values[24] is None
    assert values[-1] is not None


def test_price_trend_handles_missing_products_and_platforms(
    client: TestClient,
    shopper: Shopper,
) -> None:
    missing = client.get("/api/v1/products/99999999/price-trend")
    filtered = get(
        client,
        f"products/{shopper.product.id}/price-trend",
        platforms=["priceoye"],
    )

    assert missing.status_code == 404
    assert filtered["current"] is None
    assert filtered["average_price"] is None
    assert filtered["platforms"] == []


def test_marketplace_overview_counts_offers(
    client: TestClient,
    database_session: Session,
    shopper: Shopper,
) -> None:
    listing = database_session.get(ProductListing, shopper.listing.id)
    listing.original_price = Decimal("125")
    listing.rating = Decimal("4.5")
    add_offer(database_session, shopper, "90", is_available=False)
    database_session.commit()

    overview = get(client, "marketplaces/overview")
    item = next(
        item
        for item in overview["items"]
        if item["code"] == shopper.platform.code
    )

    assert item["listings"] == 2
    assert item["available_listings"] == 1
    assert item["products"] == 1
    assert item["rated_listings"] == 1
    assert Decimal(item["average_discount_percentage"]) == 20
    assert overview["total_listings"] >= 2


# -- Buy guidance -----------------------------------------------------------


def test_buy_guidance_ignores_the_price_of_a_sold_out_offer(
    client: TestClient,
    database_session: Session,
    shopper: Shopper,
) -> None:
    sold_out = add_offer(database_session, shopper, "40", is_available=False)
    add_price(
        database_session,
        sold_out,
        "40",
        3,
        is_available=False,
    )
    database_session.commit()
    path = f"products/{shopper.product.id}/buy-guidance"

    assert Decimal(get(client, path)["current_lowest_price"]) == 100

    listing = database_session.get(ProductListing, shopper.listing.id)
    listing.is_available = False
    database_session.commit()
    guidance = get(client, path)

    assert guidance["current_lowest_price"] is None
    assert guidance["suggestion"] == "insufficient_data"


def test_buy_guidance_confidence_uses_one_offers_own_history(
    client: TestClient,
    database_session: Session,
    shopper: Shopper,
) -> None:
    # A dearer store with a long history must not lend the cheapest offer
    # (2 prices of its own) a confidence it has not earned.
    busy = add_offer(database_session, shopper, "130")
    for day in range(1, 40):
        add_price(database_session, busy, str(125 + day % 10), day)
    database_session.commit()

    guidance = get(client, f"products/{shopper.product.id}/buy-guidance")

    assert Decimal(guidance["current_lowest_price"]) == 100
    assert guidance["observation_count"] == 2
    assert guidance["coverage_days"] == 19
    assert guidance["confidence"] == "low"
    # The busy store's highs are not mixed into this offer's average.
    assert Decimal(guidance["recent_average_price"]) == 110
    assert any("own 2 in-stock prices" in reason for reason in guidance["reasons"])


def test_comparison_ignores_the_price_of_a_sold_out_offer(
    client: TestClient,
    database_session: Session,
    shopper: Shopper,
) -> None:
    add_offer(database_session, shopper, "40", is_available=False)
    other, _listing, _platform = create_listing(
        database_session,
        current_price=Decimal("150"),
    )
    database_session.commit()
    path = "products/compare"
    product_ids = [shopper.product.id, other.id]

    summary = get(client, path, product_ids=product_ids)["summary"]
    assert summary["cheapest_product_id"] == shopper.product.id
    assert Decimal(summary["lowest_current_price"]) == 100
    assert Decimal(summary["price_gap"]) == 50

    listing = database_session.get(ProductListing, shopper.listing.id)
    listing.is_available = False
    database_session.commit()

    summary = get(client, path, product_ids=product_ids)["summary"]
    assert summary["cheapest_product_id"] == other.id


# -- Product search ---------------------------------------------------------


def test_search_puts_the_closest_name_first(
    client: TestClient,
    database_session: Session,
) -> None:
    token = f"rank{uuid4().hex[:8]}"
    names = {
        "exact": token,
        "start": f"{token} Pro",
        "inside": f"Case for {token}",
    }
    expected = []

    # Created in reverse, so neither ID nor name order gives the answer.
    for key in ("inside", "start", "exact"):
        product, _listing, _platform = create_listing(database_session)
        product.name = names[key]
        expected.insert(0, product.id)

    database_session.commit()

    def search(**params: object) -> list[int]:
        return [
            item["id"]
            for item in get(client, "products", search=token, **params)[
                "items"
            ]
        ]

    assert search() == expected
    assert search(sort_by="relevance") == expected
    assert search(sort_by="name_asc") != expected


def test_search_accepts_several_platforms_and_describes_the_offer(
    client: TestClient,
    database_session: Session,
    shopper: Shopper,
) -> None:
    other, _listing, other_platform = create_listing(database_session)
    other.name = f"{shopper.product.name} Other"
    listing = database_session.get(ProductListing, shopper.listing.id)
    listing.rating = Decimal("4.2")
    listing.review_count = 900
    single_review = add_offer(database_session, shopper, "140")
    single_review.rating = Decimal("5")
    single_review.review_count = 1
    database_session.commit()

    def search(*codes: str) -> list[dict]:
        return get(
            client,
            "products",
            search=shopper.product.name,
            platform_codes=list(codes),
        )["items"]

    assert len(search()) == 2
    assert len(search(shopper.platform.code, other_platform.code)) == 2
    (item,) = search(shopper.platform.code)

    assert item["id"] == shopper.product.id
    assert Decimal(item["review_rating"]) == Decimal("4.2")
    assert item["review_count"] == 900
    assert Decimal(item["highest_rating"]) == 5
    assert (item["offer_ram_gb"], item["offer_storage_gb"]) == (8, 256)
    assert item["last_checked_at"] is not None
