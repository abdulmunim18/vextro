"""Load a year of local test rows and publish price forecasts from the saved model.

Run from the backend directory, after the demo users and catalog exist:

    python scripts/seed_demo_users.py
    python scripts/seed_demo_catalog.py
    python scripts/seed_model_test_data.py

This does not retrain a model and does not replace saved weights. Price
forecasts are the saved ARIMA order applied to the seeded rupee history.
Inventory advice is calculated later, when the SME page asks for it, from
the seeded sales. Review text is stored for the sentiment card. There is
no consumer-interaction table, so recommendations stay in catalog order.

Where the running site shows each result:

- Price forecast: open /products/{id}. The forecast chart is the first section under the product summary.
- Fake review detection: the next section on that same page. Copied reviews are scored high.
- Review insights: further down the same page.
- Recommendations: /recommendations, also linked as "For you".
- Inventory advice: sign in as the demo SME and open /sme. The block is
  "Reorder advice from this product's sales".
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
ML_ROOT = REPO_ROOT / "ml"

if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
if str(ML_ROOT) not in sys.path:
    sys.path.insert(0, str(ML_ROOT))

from sqlalchemy import delete, func, select

from app.core.database import SessionLocal
from app.models.business_product import BusinessProduct
from app.models.canonical_product import CanonicalProduct
from app.models.organization import Organization
from app.models.review_analysis import ReviewAnalysis
from app.models.platform import Platform
from app.models.price_history import PriceHistory
from app.models.product_listing import ProductListing
from app.models.product_variant import ProductVariant
from app.models.raw_review import RawReview
from app.models.sales_import import SalesImport
from app.models.sales_record import SalesRecord
from app.models.user import User
from app.schemas.price_intelligence import (
    PriceForecastPoint,
    PriceForecastPublishRequest,
)
from app.services.price_intelligence_service import publish_price_forecast
from app.services.review_analysis_service import ReviewAnalysisService
from price_forecasting.inference import infer_price_forecast
from scripts.seed_demo_catalog import seed_demo_catalog
from scripts.seed_demo_users import seed_demo_users

PRICE_DAYS = 365
REVIEWS_PER_PRODUCT = 100
SALES_DAYS = 365
HISTORY_SOURCE = "model_test_seed"
REVIEW_PREFIX = "model-test-"
FAKE_CLUSTER = 6
FAKE_TEXT = (
    "Absolutely the best phone I have ever owned. The quality is perfect, "
    "shipping was instant, and I would buy this again without thinking."
)
FAKE_REVIEWER = "model-test-copied-buyer"
SALES_FILENAME = "model-test-sales.csv"
ORGANIZATION_SLUG = "vextro-demo-store"
MONEY = Decimal("0.01")
PATTERNS = ("rising", "falling", "stable")

REVIEW_TEXTS = (
    (
        5,
        "The build quality is excellent and the screen stays bright. Battery life lasted through a full day. Shipping was fast and the box was packed well.",
    ),
    (
        4,
        "Picture quality is sharp and the camera is reliable outdoors. Delivery took three days, which was acceptable. The phone feels durable.",
    ),
    (
        3,
        "Quality is average for the price. Shipping was on time. The battery is ordinary and the screen is fine indoors.",
    ),
    (
        2,
        "The battery drains by evening and the screen looks dull. Shipping was late and the parcel was dented. Build quality feels cheap.",
    ),
    (
        1,
        "Poor quality. The screen flickered, the battery died in a few hours, and the case cracked. Shipping took more than a week.",
    ),
    (
        5,
        "Very durable hinge and buttons. Camera quality is clear. The seller shipped it the same day and the packaging protected the corners.",
    ),
    (
        4,
        "Good sound quality and a strong battery. Shipping was quick. I have dropped it once and the body still looks intact.",
    ),
    (
        2,
        "The camera quality is noisy at night and the battery health already looks weak. Shipping was slow.",
    ),
)


def money(value: Decimal | int | str) -> Decimal:
    """Round a price to the two decimal places stored by the catalog."""

    return Decimal(str(value)).quantize(MONEY, rounding=ROUND_HALF_UP)


def daily_prices(
    end_price: Decimal,
    days: int,
    pattern: str,
    end_day: date,
    premium: Decimal,
) -> list[tuple[date, Decimal]]:
    """Build one listing's daily prices, ending on the listing's current price."""

    start_day = end_day - timedelta(days=days - 1)
    target = money(end_price * premium)
    points: list[tuple[date, Decimal]] = []
    for index in range(days):
        progress = Decimal(index) / Decimal(days - 1)
        if pattern == "rising":
            factor = Decimal("0.82") + (Decimal("0.18") * progress)
        elif pattern == "falling":
            factor = Decimal("1.16") - (Decimal("0.16") * progress)
        else:
            factor = Decimal("1.01") if index % 2 == 0 else Decimal("0.99")
        points.append((start_day + timedelta(days=index), money(target * factor)))
    points[-1] = (end_day, target)
    return points


def lowest_series(
    series_by_listing: list[list[tuple[date, Decimal]]],
) -> list[tuple[date, Decimal]]:
    """Use the cheaper listing on each day, matching the product-page chart."""

    by_day: dict[date, Decimal] = {}
    for series in series_by_listing:
        for observed_day, price in series:
            current = by_day.get(observed_day)
            if current is None or price < current:
                by_day[observed_day] = price
    return sorted(by_day.items())


def review_listing(session, listings: list[ProductListing]) -> ProductListing:
    """Prefer the PriceOye offer, because that store's review text is shown."""

    platforms = {
        platform.id: platform.code
        for platform in session.scalars(
            select(Platform).where(
                Platform.id.in_([listing.platform_id for listing in listings])
            )
        )
    }
    for listing in listings:
        if platforms.get(listing.platform_id) == "priceoye":
            return listing
    return listings[0]


def review_row(product_id: int, index: int) -> tuple[int, str]:
    """Pick a repeated review and keep each copy distinguishable."""

    rating, text = REVIEW_TEXTS[index % len(REVIEW_TEXTS)]
    return rating, f"{text} Sample note {product_id}-{index}."


def sale_quantity(day_index: int, product_index: int) -> int:
    """A repeating weekly quantity. Every value is at least one."""

    weekend = 2 if day_index % 7 >= 5 else 0
    return 1 + (product_index % 3) + weekend + (day_index % 3)


def saved_holdout_errors() -> tuple[Decimal, Decimal, Decimal]:
    """Read the measured Tesco hold-out. These figures are in GBP."""

    evaluation = json.loads(
        (ML_ROOT / "artifacts" / "price_arima" / "evaluation.json").read_text(
            encoding="utf-8"
        )
    )
    holdout = evaluation["holdout_test"]["arima"]
    return (
        money(holdout["mae"]),
        money(holdout["rmse"]),
        money(holdout["mape"]),
    )


def ensure_demo_base() -> None:
    """Create the demo accounts and five catalog products when they are absent."""

    with SessionLocal() as session:
        user_count = session.scalar(
            select(User.id).where(User.email == "demo.sme@vextro.com")
        )
        product_count = session.scalar(select(CanonicalProduct.id).limit(1))
    if user_count is None:
        os.environ.setdefault("VEXTRO_DEMO_PASSWORD", "VextroDemo@2026!")
        seed_demo_users()
    if product_count is None:
        seed_demo_catalog()


def seed_model_test_data() -> None:
    """Replace this seed's previous rows, then publish one forecast per variant."""

    ensure_demo_base()
    generated_at = datetime.now(timezone.utc)
    end_day = generated_at.date()
    mae, rmse, mape = saved_holdout_errors()

    with SessionLocal() as session:
        organization = session.scalar(
            select(Organization).where(Organization.slug == ORGANIZATION_SLUG)
        )
        sme_user = session.scalar(
            select(User).where(User.email == "demo.sme@vextro.com")
        )
        if organization is None or sme_user is None:
            raise RuntimeError(
                "The demo SME workspace is missing. Run seed_demo_users.py first."
            )

        products = list(
            session.scalars(
                select(CanonicalProduct)
                .where(CanonicalProduct.is_active.is_(True))
                .order_by(CanonicalProduct.id)
            ).all()
        )
        if not products:
            raise RuntimeError("The catalog is empty. Run seed_demo_catalog.py first.")

        session.execute(delete(PriceHistory).where(PriceHistory.source == HISTORY_SOURCE))
        session.execute(
            delete(RawReview).where(
                RawReview.external_review_id.startswith(REVIEW_PREFIX)
            )
        )
        old_imports = list(
            session.scalars(
                select(SalesImport).where(
                    SalesImport.organization_id == organization.id,
                    SalesImport.original_filename == SALES_FILENAME,
                )
            ).all()
        )
        for old_import in old_imports:
            session.delete(old_import)
        session.flush()

        price_rows = 0
        review_rows = 0
        forecast_count = 0
        sales_rows: list[SalesRecord] = []
        source_row = 1

        for product_index, product in enumerate(products):
            variants = list(
                session.scalars(
                    select(ProductVariant).where(
                        ProductVariant.canonical_product_id == product.id,
                        ProductVariant.is_active.is_(True),
                    )
                ).all()
            )
            listings = list(
                session.scalars(
                    select(ProductListing)
                    .join(
                        ProductVariant,
                        ProductVariant.id == ProductListing.product_variant_id,
                    )
                    .where(ProductVariant.canonical_product_id == product.id)
                    .order_by(ProductListing.id)
                ).all()
            )
            if not variants or not listings:
                continue

            pattern = PATTERNS[product_index % len(PATTERNS)]
            series_by_listing: list[list[tuple[date, Decimal]]] = []
            for listing_index, listing in enumerate(listings):
                premium = Decimal("1.00") if listing_index == 0 else Decimal("1.03")
                series = daily_prices(
                    listing.current_price,
                    PRICE_DAYS,
                    pattern,
                    end_day,
                    premium,
                )
                series_by_listing.append(series)
                for observed_day, price in series:
                    session.add(
                        PriceHistory(
                            listing_id=listing.id,
                            price=price,
                            original_price=money(price * Decimal("1.04")),
                            currency=listing.currency,
                            is_available=True,
                            source=HISTORY_SOURCE,
                            captured_at=datetime.combine(
                                observed_day,
                                time(12, 0),
                                tzinfo=timezone.utc,
                            ),
                        )
                    )
                    price_rows += 1

            listing = review_listing(session, listings)
            for review_index in range(REVIEWS_PER_PRODUCT):
                is_copied = review_index >= REVIEWS_PER_PRODUCT - FAKE_CLUSTER
                rating, text = review_row(product.id, review_index)
                if is_copied:
                    rating = 5
                    text = FAKE_TEXT
                external_id = f"{REVIEW_PREFIX}{product.id}-{review_index}"
                reviewed_on = end_day - timedelta(days=review_index % PRICE_DAYS)
                session.add(
                    RawReview(
                        platform_id=listing.platform_id,
                        product_listing_id=listing.id,
                        seller_id=listing.seller_id,
                        external_review_id=external_id,
                        review_fingerprint=hashlib.sha256(
                            external_id.encode("utf-8")
                        ).hexdigest(),
                        reviewer_external_id=(
                            FAKE_REVIEWER if is_copied else None
                        ),
                        reviewer_display_name=(
                            "Copied buyer"
                            if is_copied
                            else f"Model test reviewer {review_index + 1}"
                        ),
                        rating=rating,
                        review_text=text,
                        reviewed_at=datetime.combine(
                            end_day if is_copied else reviewed_on,
                            time(9, review_index % 6 if is_copied else 0),
                            tzinfo=timezone.utc,
                        ),
                        verified_purchase=False if is_copied else review_index % 2 == 0,
                        helpful_count=review_index % 12,
                        source_url=listing.product_url,
                        raw_metadata={
                            "source": HISTORY_SOURCE,
                            "purpose": "local model test",
                        },
                    )
                )
                review_rows += 1
            session.flush()
            ReviewAnalysisService().analyze_listing(session, listing.id)

            business_product = session.scalar(
                select(BusinessProduct).where(
                    BusinessProduct.organization_id == organization.id,
                    BusinessProduct.sku == f"MODEL-TEST-{product.id}",
                )
            )
            if business_product is None:
                business_product = BusinessProduct(
                    organization_id=organization.id,
                    canonical_product_id=product.id,
                    name=product.name,
                    sku=f"MODEL-TEST-{product.id}",
                    cost_price=money(listing.current_price * Decimal("0.86")),
                    selling_price=listing.current_price,
                    currency="PKR",
                    stock_level=8,
                    reorder_level=5,
                    is_active=True,
                )
                session.add(business_product)
                session.flush()
            else:
                business_product.canonical_product_id = product.id
                business_product.name = product.name
                business_product.selling_price = listing.current_price
                business_product.stock_level = 8
                business_product.reorder_level = 5
                business_product.is_active = True

            for day_index in range(SALES_DAYS):
                sale_day = end_day - timedelta(days=SALES_DAYS - 1 - day_index)
                quantity = sale_quantity(day_index, product_index)
                unit_price = listing.current_price
                sales_rows.append(
                    SalesRecord(
                        business_product_id=business_product.id,
                        source_row_number=source_row,
                        sale_date=sale_day,
                        quantity=quantity,
                        unit_price=unit_price,
                        total_revenue=money(unit_price * quantity),
                        currency="PKR",
                    )
                )
                source_row += 1

            observed = lowest_series(series_by_listing)
            decision = infer_price_forecast(
                product.id,
                [{"date": observed_day, "price": price} for observed_day, price in observed],
                currency="PKR",
                horizon_days=14,
            )
            limitations = [
                (
                    "MAE, RMSE, and MAPE shown with this forecast are the saved "
                    "Tesco Nescafe 300g hold-out in GBP. They were not calculated "
                    "on this PKR history."
                ),
                *list(decision["limitations"]),
            ]
            for variant in variants:
                publish_price_forecast(
                    session,
                    PriceForecastPublishRequest(
                        product_variant_id=variant.id,
                        model_name=str(decision["model_name"]),
                        model_version=str(decision["model_version"]),
                        horizon_days=int(decision["horizon_days"]),
                        currency="PKR",
                        training_observation_count=len(observed),
                        training_started_at=datetime.combine(
                            observed[0][0],
                            time(0, 0),
                            tzinfo=timezone.utc,
                        ),
                        training_ended_at=datetime.combine(
                            observed[-1][0],
                            time(0, 0),
                            tzinfo=timezone.utc,
                        ),
                        mae=mae,
                        rmse=rmse,
                        mape=mape,
                        confidence=decision["confidence_label"],
                        forecast=[
                            PriceForecastPoint(
                                forecast_date=point["forecast_date"],
                                predicted_price=point["predicted_price"],
                            )
                            for point in decision["forecast"]
                        ],
                        limitations=limitations[:20],
                        generated_at=generated_at,
                    ),
                )
                forecast_count += 1

        sales_import = SalesImport(
            organization_id=organization.id,
            uploaded_by_user_id=sme_user.id,
            original_filename=SALES_FILENAME,
            status="completed",
            total_rows=len(sales_rows),
            accepted_rows=len(sales_rows),
            rejected_rows=0,
            completed_at=generated_at,
        )
        session.add(sales_import)
        session.flush()
        for record in sales_rows:
            record.sales_import_id = sales_import.id
            session.add(record)
        session.commit()
        flagged = session.scalar(
            select(func.count())
            .select_from(ReviewAnalysis)
            .where(ReviewAnalysis.suspicion_level == "high")
        )

    print("Model test seed is ready.")
    print(f"- Price history rows: {price_rows}")
    print(f"- Stored reviews: {review_rows}")
    print(f"- High-suspicion reviews: {flagged}")
    print(f"- Sales rows: {len(sales_rows)}")
    print(f"- Published price forecasts: {forecast_count}")
    print("Open /products/1. Price forecast and fake-review detection are on that page.")
    print("Open /recommendations for the catalog ranking.")
    print("Sign in as demo.sme@vextro.com and open /sme, then calculate advice.")
    print(
        "Review scoring still needs the sentiment packages. "
        "Until those are installed the review card names that limit and keeps the stored review count."
    )


if __name__ == "__main__":
    seed_model_test_data()
