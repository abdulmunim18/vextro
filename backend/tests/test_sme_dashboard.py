"""Tests for the SME workspace dashboard calculations and APIs."""

from collections.abc import Generator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.business_product import BusinessProduct
from app.models.competitor_watchlist import CompetitorWatchlist
from app.models.notification_event import (
    EVENT_TYPE_COMPETITOR_RISK,
    NotificationEvent,
)
from app.models.organization import Organization
from app.models.platform import Platform
from app.models.price_history import PriceHistory
from app.models.product_image import ProductImage
from app.models.product_listing import ProductListing
from app.models.sales_import import SalesImport
from app.models.sales_record import SalesRecord
from app.services.sme_dashboard_service import (
    calculate_score,
    evaluate_pricing,
    score_label,
)
from tests.notification_factories import create_listing
from tests.test_sales_imports import register_and_login


ORGANIZATIONS = "/api/v1/sme/organizations"

ENDPOINTS = (
    "dashboard",
    "top-products",
    "alerts",
    "demand-forecast",
    "reorder-recommendations",
    "pricing-overview",
    "competitor-movements",
    "search?q=galaxy",
)


@dataclass
class Workspace:
    """One SME organization with a product and a monitored competitor."""

    headers: dict[str, str]
    organization: Organization
    product: BusinessProduct
    listing: ProductListing
    platform: Platform

    @property
    def url(self) -> str:
        return f"{ORGANIZATIONS}/{self.organization.id}"


def create_organization(
    client: TestClient,
    headers: dict[str, str],
) -> int:
    response = client.post(
        ORGANIZATIONS,
        headers=headers,
        json={"name": f"Dashboard Shop {uuid4().hex[:10]}"},
    )
    assert response.status_code == 201

    return int(response.json()["id"])


def add_price(
    session: Session,
    listing: ProductListing,
    price: str,
    captured_at: datetime,
    *,
    is_available: bool = True,
) -> None:
    session.add(
        PriceHistory(
            listing_id=listing.id,
            price=Decimal(price),
            currency="PKR",
            is_available=is_available,
            captured_at=captured_at,
        )
    )


def add_sales(
    session: Session,
    workspace: Workspace,
    quantities: list[int],
) -> None:
    """Add one sale a day, the last one today. Zero means no sale."""

    today = datetime.now(settings.digest_zoneinfo).date()
    sales_import = SalesImport(
        organization_id=workspace.organization.id,
        uploaded_by_user_id=workspace.organization.owner_user_id,
        original_filename="sales.csv",
        status="completed",
        total_rows=len(quantities),
        accepted_rows=len(quantities),
    )
    session.add(sales_import)
    session.flush()

    for index, quantity in enumerate(quantities):
        if quantity:
            session.add(
                SalesRecord(
                    sales_import_id=sales_import.id,
                    business_product_id=workspace.product.id,
                    source_row_number=index + 1,
                    sale_date=(
                        today - timedelta(days=len(quantities) - 1 - index)
                    ),
                    quantity=quantity,
                    unit_price=Decimal("100"),
                    total_revenue=Decimal("100") * quantity,
                    currency="PKR",
                )
            )

    session.commit()


@pytest.fixture
def workspace(
    client: TestClient,
    database_session: Session,
) -> Generator[Workspace, None, None]:
    """Own price 110 against one competitor: 120, then 100 two days ago."""

    now = datetime.now(timezone.utc)
    headers = register_and_login(
        client,
        account_type="sme",
        prefix="dashboard",
    )
    organization = database_session.get(
        Organization,
        create_organization(client, headers),
    )
    canonical, listing, platform = create_listing(
        database_session,
        current_price=Decimal("100"),
    )
    listing.first_seen_at = now - timedelta(days=30)
    product = BusinessProduct(
        organization_id=organization.id,
        canonical_product_id=canonical.id,
        name="My Galaxy A55",
        sku=f"GAL-{uuid4().hex[:8]}".upper(),
        cost_price=Decimal("80"),
        selling_price=Decimal("110"),
        stock_level=3,
        reorder_level=5,
        created_at=now - timedelta(days=20),
    )
    database_session.add_all(
        [
            product,
            ProductImage(
                canonical_product_id=canonical.id,
                image_url="https://example.com/second.jpg",
                sort_order=0,
            ),
            ProductImage(
                canonical_product_id=canonical.id,
                image_url="https://example.com/primary.jpg",
                is_primary=True,
                sort_order=1,
            ),
        ]
    )
    database_session.flush()
    database_session.add(
        CompetitorWatchlist(
            organization_id=organization.id,
            business_product_id=product.id,
            listing_id=listing.id,
            created_at=now - timedelta(days=15),
        )
    )
    add_price(database_session, listing, "120", now - timedelta(days=30))
    add_price(database_session, listing, "100", now - timedelta(days=2))
    database_session.commit()

    yield Workspace(headers, organization, product, listing, platform)

    # Market figures cover every listing, so later tests must not see it.
    platform.is_active = False
    database_session.commit()


def get(
    client: TestClient,
    workspace: Workspace,
    path: str,
    **params: object,
) -> dict:
    response = client.get(
        f"{workspace.url}/{path}",
        headers=workspace.headers,
        params=params,
    )
    assert response.status_code == 200, response.text

    return response.json()


# -- Calculations -----------------------------------------------------------


def test_score_follows_the_documented_formula() -> None:
    prices = [Decimal("100"), Decimal("100")]

    assert calculate_score(Decimal("100"), prices) == 100
    assert calculate_score(Decimal("90"), prices) == 100
    # 5% above both the average and the lowest: 100 - 30 - 10.
    assert calculate_score(Decimal("105"), prices) == 60
    assert calculate_score(Decimal("200"), prices) == 0


@pytest.mark.parametrize(
    ("score", "label"),
    [
        (None, None),
        (100, "good"),
        (75, "good"),
        (74, "below_average"),
        (60, "below_average"),
        (59, "poor"),
        (0, "poor"),
    ],
)
def test_score_labels(score: int | None, label: str | None) -> None:
    assert score_label(score) == label


@pytest.mark.parametrize(
    ("own", "cost", "prices", "expected", "suggested"),
    [
        # Above the average, with enough margin to come down.
        ("110", "50", ["90", "110"], "decrease", ("90", "100")),
        # The lowest competitor would break the 10% margin, so it stops at
        # 85.5 / 0.9 = 95.
        ("110", "85.5", ["90", "110"], "decrease", ("95", "100")),
        # An unknown cost cannot limit the suggestion.
        ("110", None, ["90", "110"], "decrease", ("90", "100")),
        # Even the average would break the margin.
        ("110", "95", ["90", "110"], "at_risk", (None, None)),
        # Margin under 10% with room below the average, and without it.
        ("100", "94.5", ["120", "120"], "increase", ("105", "120")),
        ("100", "94.5", ["100", "100"], "at_risk", (None, None)),
        # At the average, but one competitor is far cheaper.
        ("100", "50", ["80", "120"], "at_risk", (None, None)),
        # More than 3% under the lowest competitor.
        ("90", "50", ["100", "110"], "increase", ("100", "100")),
        ("99", "50", ["100", "100"], "hold", (None, None)),
        ("100", "50", ["100", "100"], "hold", (None, None)),
        # Nothing to compare.
        ("100", "50", [], "no_data", (None, None)),
        (None, "50", ["100"], "no_data", (None, None)),
    ],
)
def test_each_position_gets_one_recommendation(
    own: str | None,
    cost: str | None,
    prices: list[str],
    expected: str,
    suggested: tuple[str | None, str | None],
) -> None:
    evaluation = evaluate_pricing(
        own_price=Decimal(own) if own else None,
        cost_price=Decimal(cost) if cost else None,
        competitors=[(Decimal(price), Decimal("5")) for price in prices],
    )

    assert evaluation.recommendation == expected
    assert (evaluation.suggested_min, evaluation.suggested_max) == tuple(
        Decimal(value) if value else None for value in suggested
    )
    assert (evaluation.score is None) == (expected == "no_data")


# -- Access and validation --------------------------------------------------


@pytest.mark.parametrize("path", ENDPOINTS)
def test_endpoints_require_an_sme_with_access(
    client: TestClient,
    workspace: Workspace,
    path: str,
) -> None:
    url = f"{workspace.url}/{path}"
    consumer = register_and_login(
        client,
        account_type="consumer",
        prefix="dashboard-consumer",
    )
    other_sme = register_and_login(
        client,
        account_type="sme",
        prefix="dashboard-other",
    )

    assert client.get(url).status_code == 401
    assert client.get(url, headers=consumer).status_code == 403
    assert client.get(url, headers=other_sme).status_code == 404


def test_price_movement_is_limited_to_the_organization(
    client: TestClient,
    workspace: Workspace,
) -> None:
    other_sme = register_and_login(
        client,
        account_type="sme",
        prefix="dashboard-other",
    )
    other_organization_id = create_organization(client, other_sme)
    path = f"products/{workspace.product.id}/price-movement"

    assert (
        client.get(f"{workspace.url}/{path}", headers=other_sme).status_code
        == 404
    )
    assert (
        client.get(
            f"{ORGANIZATIONS}/{other_organization_id}/{path}",
            headers=other_sme,
        ).status_code
        == 404
    )


def test_invalid_dates_and_horizons_are_rejected(
    client: TestClient,
    workspace: Workspace,
) -> None:
    today = datetime.now(settings.digest_zoneinfo).date()

    def status_of(path: str, **params: object) -> int:
        return client.get(
            f"{workspace.url}/{path}",
            headers=workspace.headers,
            params=params,
        ).status_code

    assert status_of("dashboard", end_date=today + timedelta(days=1)) == 422
    assert (
        status_of(
            "dashboard",
            start_date=today,
            end_date=today - timedelta(days=1),
        )
        == 422
    )
    assert (
        status_of("dashboard", start_date=today - timedelta(days=90)) == 422
    )
    assert (
        status_of("dashboard", start_date=today - timedelta(days=89)) == 200
    )
    # The forecast model has no 60 or 90-day horizon.
    assert status_of("demand-forecast", horizon_days=60) == 422
    assert status_of("demand-forecast", horizon_days=90) == 422
    assert status_of("demand-forecast", horizon_days=14) == 200


# -- Empty workspace --------------------------------------------------------


def test_empty_workspace_returns_no_invented_values(
    client: TestClient,
) -> None:
    headers = register_and_login(
        client,
        account_type="sme",
        prefix="dashboard-empty",
    )
    url = f"{ORGANIZATIONS}/{create_organization(client, headers)}"

    def read(path: str) -> dict:
        response = client.get(f"{url}/{path}", headers=headers)
        assert response.status_code == 200, response.text
        return response.json()

    dashboard = read("dashboard")
    assert dashboard["pricing_gaps"] == []
    assert dashboard["recent_alerts"] == []
    assert dashboard["top_products"] == []
    assert dashboard["latest_sale_date"] is None

    for metric in dashboard["metrics"].values():
        assert metric["value"] == 0
        assert metric["change_percentage"] is None

    forecast = read("demand-forecast")
    assert forecast["total_units"] is None
    assert forecast["points"] == []

    pricing = read("pricing-overview")
    assert pricing["average_score"] is None
    assert pricing["tip_product_id"] is None
    assert pricing["items"] == []

    assert read("reorder-recommendations")["items"] == []
    assert read("competitor-movements")["items"] == []
    assert read("alerts")["items"] == []
    assert read("top-products")["items"] == []


# -- Overview ---------------------------------------------------------------


def test_dashboard_compares_prices_and_counts_growth(
    client: TestClient,
    database_session: Session,
    workspace: Workspace,
) -> None:
    database_session.add(
        BusinessProduct(
            organization_id=workspace.organization.id,
            name="Added today",
            stock_level=50,
            reorder_level=5,
        )
    )
    database_session.commit()

    dashboard = get(client, workspace, "dashboard")
    metrics = dashboard["metrics"]

    assert dashboard["period"]["days"] == 7
    assert metrics["tracked_skus"]["value"] == 2
    assert metrics["tracked_skus"]["previous_value"] == 1
    assert Decimal(metrics["tracked_skus"]["change_percentage"]) == 100
    assert len(metrics["tracked_skus"]["trend"]) == 7
    assert metrics["competitor_listings"]["value"] == 1
    assert metrics["competitor_listings"]["previous_value"] == 1

    # Stock has no history, so it must not show a change or a trend.
    assert metrics["low_stock_items"]["value"] == 1
    assert metrics["low_stock_items"]["previous_value"] is None
    assert metrics["low_stock_items"]["change_percentage"] is None
    assert metrics["low_stock_items"]["trend"] == []

    assert dashboard["pricing_gap_total"] == 1
    gap = dashboard["pricing_gaps"][0]
    assert gap["product"]["image_url"] == "https://example.com/primary.jpg"
    assert Decimal(gap["lowest_competitor_price"]) == 100
    assert gap["lowest_competitor_platform"] == workspace.platform.name
    assert Decimal(gap["price_gap_percentage"]) == 10
    trend = [Decimal(point["value"]) for point in gap["trend"]]
    assert trend[0] == 120
    assert trend[-1] == 100


def test_an_unavailable_competitor_is_not_the_lowest_price(
    client: TestClient,
    database_session: Session,
    workspace: Workspace,
) -> None:
    listing = database_session.get(ProductListing, workspace.listing.id)
    listing.is_available = False
    database_session.commit()

    assert get(client, workspace, "dashboard")["pricing_gaps"] == []
    pricing = get(client, workspace, "pricing-overview")
    assert pricing["items"][0]["recommendation"] == "no_data"
    assert pricing["items"][0]["competitors"][0]["is_available"] is False
    assert pricing["average_score"] is None


def test_platform_filter_limits_competitor_data(
    client: TestClient,
    workspace: Workspace,
) -> None:
    matching = get(
        client,
        workspace,
        "dashboard",
        platforms=[workspace.platform.code],
    )
    other = get(client, workspace, "dashboard", platforms=["priceoye"])

    assert matching["metrics"]["competitor_listings"]["value"] == 1
    assert matching["market_snapshot"]["platforms"] == [
        workspace.platform.name
    ]
    assert other["metrics"]["competitor_listings"]["value"] == 0
    assert other["pricing_gaps"] == []
    # The marketplace filter does not hide the SME's own products.
    assert other["metrics"]["tracked_skus"]["value"] == 1


def test_market_snapshot_compares_the_same_listings(
    client: TestClient,
    database_session: Session,
    workspace: Workspace,
) -> None:
    """A listing found today changes the average but not the comparison."""

    now = datetime.now(timezone.utc)
    listing = database_session.get(ProductListing, workspace.listing.id)
    listing.original_price = Decimal("125")
    database_session.add(
        ProductListing(
            platform_id=workspace.platform.id,
            product_variant_id=listing.product_variant_id,
            external_id=f"new-{uuid4().hex}",
            title="Newly found listing",
            product_url="https://example.com/new",
            current_price=Decimal("50"),
            original_price=Decimal("100"),
            is_available=True,
            first_seen_at=now,
        )
    )
    database_session.commit()

    snapshot = get(
        client,
        workspace,
        "dashboard",
        platforms=[workspace.platform.code],
    )["market_snapshot"]

    assert snapshot["listings_count"] == 2
    assert snapshot["compared_listings_count"] == 1
    # (20% + 50%) / 2 now; only the older listing is compared: 0% to 20%.
    discount = snapshot["average_discount_percentage"]
    assert Decimal(discount["value"]) == 35
    assert Decimal(discount["change"]) == 20
    assert Decimal(snapshot["out_of_stock_percentage"]["value"]) == 0
    # This marketplace category was crawled before, so the listing is new.
    assert snapshot["new_listings"] == 1
    assert snapshot["new_listings_change_percentage"] is None


def test_a_first_crawl_is_not_counted_as_new_listings(
    client: TestClient,
    database_session: Session,
    workspace: Workspace,
) -> None:
    listing = database_session.get(ProductListing, workspace.listing.id)
    listing.first_seen_at = datetime.now(timezone.utc)
    database_session.commit()

    snapshot = get(
        client,
        workspace,
        "dashboard",
        platforms=[workspace.platform.code],
    )["market_snapshot"]

    assert snapshot["new_listings"] == 0


# -- Alerts -----------------------------------------------------------------


def test_alerts_cover_stock_prices_listings_and_risk(
    client: TestClient,
    database_session: Session,
    workspace: Workspace,
) -> None:
    now = datetime.now(timezone.utc)
    database_session.add(
        ProductListing(
            platform_id=workspace.platform.id,
            product_variant_id=workspace.listing.product_variant_id,
            external_id=f"alert-{uuid4().hex}",
            title="New competitor",
            product_url="https://example.com/competitor",
            current_price=Decimal("105"),
            first_seen_at=now - timedelta(days=1),
        )
    )

    for organization_id in (workspace.organization.id, 999_999):
        database_session.add(
            NotificationEvent(
                user_id=workspace.organization.owner_user_id,
                event_key=f"dashboard:{uuid4().hex}",
                event_type=EVENT_TYPE_COMPETITOR_RISK,
                title="Competitor price risk detected",
                body="My Galaxy A55 is 10% above a competitor.",
                payload={
                    "organization_id": organization_id,
                    "marketplace": workspace.platform.name,
                },
            )
        )

    database_session.commit()

    alerts = get(client, workspace, "alerts")
    assert alerts["counts"] == {
        "low_stock": 1,
        "price_drop": 1,
        "new_listing": 1,
        "price_risk": 1,
    }
    # Stock has no event time, so it comes first without one.
    assert alerts["items"][0]["type"] == "low_stock"
    assert alerts["items"][0]["occurred_at"] is None
    assert [item["type"] for item in alerts["items"][1:]] == [
        "price_risk",
        "new_listing",
        "price_drop",
    ]

    filtered = get(client, workspace, "alerts", alert_type="price_drop")
    assert filtered["total"] == 1
    assert filtered["counts"]["new_listing"] == 1
    assert "PKR 120 to 100" in filtered["items"][0]["message"]

    page = get(client, workspace, "alerts", limit=1, offset=1)
    assert page["total"] == 4
    assert page["items"][0]["type"] == "price_risk"

    dashboard = get(client, workspace, "dashboard")
    assert dashboard["metrics"]["pricing_alerts"]["value"] == 1
    assert len(dashboard["recent_alerts"]) == 3
    assert (
        get(
            client,
            workspace,
            "dashboard",
            platforms=["priceoye"],
        )["metrics"]["pricing_alerts"]["value"]
        == 0
    )


# -- Sales, forecast and reorder --------------------------------------------


def test_top_products_compare_with_the_previous_period(
    client: TestClient,
    database_session: Session,
    workspace: Workspace,
) -> None:
    add_sales(database_session, workspace, [1] * 7 + [2] * 7)

    result = get(client, workspace, "top-products")
    item = result["items"][0]

    assert result["total"] == 1
    assert item["units_sold"] == 14
    assert Decimal(item["revenue"]) == 1400
    assert Decimal(item["previous_revenue"]) == 700
    assert Decimal(item["change_percentage"]) == 100


def test_forecast_spreads_the_existing_estimate_by_weekday(
    client: TestClient,
    database_session: Session,
    workspace: Workspace,
) -> None:
    # Two units a day, and nine on the first day of each week: 21 a week.
    add_sales(database_session, workspace, [9, 2, 2, 2, 2, 2, 2] * 5)

    forecast = get(client, workspace, "demand-forecast", horizon_days=7)
    units = [Decimal(point["units"]) for point in forecast["points"]]

    assert forecast["products_included"] == 1
    assert forecast["uses_weekday_pattern"] is True
    assert len(units) == 7
    assert Decimal(forecast["total_units"]) == 21
    assert sorted(units) == [2, 2, 2, 2, 2, 2, 9]
    # The sales end today, so the next day repeats the first weekday.
    assert units[0] == 9
    assert forecast["previous_units"] == 21
    assert Decimal(forecast["change_percentage"]) == 0
    assert [category["name"] for category in forecast["categories"]]

    other_category = get(
        client,
        workspace,
        "demand-forecast",
        category_id=forecast["categories"][0]["id"] + 100_000,
    )
    assert other_category["total_units"] is None


def test_forecast_change_needs_enough_history(
    client: TestClient,
    database_session: Session,
    workspace: Workspace,
) -> None:
    add_sales(database_session, workspace, [3] * 10)

    forecast = get(client, workspace, "demand-forecast", horizon_days=30)

    assert Decimal(forecast["total_units"]) == 90
    assert forecast["uses_weekday_pattern"] is False
    assert forecast["previous_units"] is None
    assert forecast["change_percentage"] is None


def test_one_day_of_sales_is_not_a_forecast(
    client: TestClient,
    database_session: Session,
    workspace: Workspace,
) -> None:
    add_sales(database_session, workspace, [5])

    forecast = get(client, workspace, "demand-forecast")
    assert forecast["total_units"] is None
    assert forecast["products_without_enough_sales"] == 1

    item = get(client, workspace, "reorder-recommendations")["items"][0]
    assert item["suggested_order_quantity"] is None
    assert item["forecast_demand"] is None


def test_reorder_uses_sales_and_changes_nothing(
    client: TestClient,
    database_session: Session,
    workspace: Workspace,
) -> None:
    add_sales(database_session, workspace, [3] * 14)

    result = get(client, workspace, "reorder-recommendations")
    item = result["items"][0]

    # A steady 3 a day needs no safety stock: 21 for the 7-day lead time and
    # 42 with the planning week, less the 3 in stock.
    assert Decimal(item["reorder_point"]) == 21
    assert Decimal(item["recommended_stock"]) == 42
    assert item["suggested_order_quantity"] == 39
    assert Decimal(item["days_of_cover"]) == 1
    assert Decimal(item["forecast_demand"]) == 90

    longer = get(
        client,
        workspace,
        "reorder-recommendations",
        lead_time_days=14,
    )
    assert longer["items"][0]["suggested_order_quantity"] == 60

    stored = database_session.execute(
        select(
            BusinessProduct.stock_level,
            BusinessProduct.reorder_level,
        ).where(BusinessProduct.id == workspace.product.id)
    ).one()
    assert tuple(stored) == (3, 5)


# -- Pricing advisor --------------------------------------------------------


def test_pricing_overview_scores_and_summarises(
    client: TestClient,
    workspace: Workspace,
) -> None:
    pricing = get(client, workspace, "pricing-overview")
    item = pricing["items"][0]

    # 10% above the only competitor: 100 - 60 - 20.
    assert item["score"] == 20
    assert item["score_label"] == "poor"
    assert item["recommendation"] == "decrease"
    assert Decimal(item["price_gap"]) == 10
    assert Decimal(item["suggested_price_max"]) == 100
    assert Decimal(item["margin_percentage"]) == Decimal("27.3")
    # Seven days ago the competitor was at 120, which scored 100.
    assert pricing["average_score"] == 20
    assert pricing["average_score_change"] == -80
    assert pricing["monitored_skus"] == 1
    assert pricing["monitored_skus_change"] == 0
    assert pricing["price_changes"] == 1
    assert pricing["price_changes_change"] == 1
    assert pricing["summary"]["total"] == 1
    assert pricing["summary"]["decrease"] == 1
    assert pricing["summary"]["opportunities"] == 1
    assert pricing["tip_product_id"] == workspace.product.id


def test_score_change_is_hidden_for_past_dates(
    client: TestClient,
    workspace: Workspace,
) -> None:
    yesterday = datetime.now(
        settings.digest_zoneinfo,
    ).date() - timedelta(days=1)

    pricing = get(
        client,
        workspace,
        "pricing-overview",
        end_date=yesterday,
    )

    assert pricing["period"]["is_current"] is False
    assert pricing["average_score"] == 20
    assert pricing["average_score_change"] is None


def test_competitor_movements_and_price_movement(
    client: TestClient,
    workspace: Workspace,
) -> None:
    movement = get(client, workspace, "competitor-movements", days=7)
    competitor = movement["items"][0]

    assert competitor["competitor"] == workspace.platform.name
    assert competitor["price_changes"] == 1
    assert Decimal(competitor["average_change_percentage"]) == Decimal(
        "-16.7"
    )
    assert len(competitor["trend"]) == 7

    chart = get(
        client,
        workspace,
        f"products/{workspace.product.id}/price-movement",
    )
    listing_key = str(workspace.listing.id)

    assert Decimal(chart["own_price"]) == 110
    assert [line["listing_id"] for line in chart["series"]] == [
        workspace.listing.id
    ]
    assert len(chart["points"]) == 7
    first, last = chart["points"][0], chart["points"][-1]
    assert Decimal(first["competitors"][listing_key]) == 120
    assert Decimal(first["market_average"]) == 120
    assert Decimal(last["competitors"][listing_key]) == 100


def test_out_of_stock_days_are_gaps_in_the_chart(
    client: TestClient,
    database_session: Session,
    workspace: Workspace,
) -> None:
    now = datetime.now(timezone.utc)
    add_price(
        database_session,
        workspace.listing,
        "120",
        now - timedelta(days=5),
        is_available=False,
    )
    database_session.commit()

    chart = get(
        client,
        workspace,
        f"products/{workspace.product.id}/price-movement",
    )
    values = [
        point["competitors"][str(workspace.listing.id)]
        for point in chart["points"]
    ]

    assert values[0] is not None
    assert None in values
    assert values[-1] is not None
    # Going out of stock at the same price is not a price change.
    assert (
        get(client, workspace, "pricing-overview")["price_changes"] == 1
    )


# -- Search -----------------------------------------------------------------


def test_search_finds_skus_categories_and_competitors(
    client: TestClient,
    workspace: Workspace,
) -> None:
    by_sku = get(client, workspace, "search", q=workspace.product.sku.lower())
    assert [
        item["product"]["business_product_id"] for item in by_sku["products"]
    ] == [workspace.product.id]
    assert by_sku["products"][0]["is_monitored"] is True
    assert by_sku["competitors"] == []

    by_category = get(client, workspace, "search", q="notify category")
    assert len(by_category["categories"]) == 1

    by_platform = get(client, workspace, "search", q=workspace.platform.name)
    assert by_platform["competitors"][0]["listings"] == 1
