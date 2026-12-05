"""Business logic for marketplace acquisition ingestion."""

import logging
from typing import get_args

from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.models.price_history import PriceHistory
from app.repositories.acquisition_repository import (
    AcquisitionRepository,
)
from app.schemas.acquisition import (
    AcquisitionListingInput,
    AcquisitionListingResponse,
    AcquisitionBulkInput,
    AcquisitionBulkItemResponse,
    AcquisitionBulkResponse,
    PlatformCode,
)
from app.services.price_alert_service import (
    evaluate_price_alerts_for_capture,
)
from app.services.currency_service import (
    BASE_CURRENCY,
    to_pkr,
)
from app.services.competitor_alert_service import (
    evaluate_competitor_risk_alerts,
)
from app.services.notification_dispatcher import (
    dispatch_pending_deliveries,
)
from app.services.product_image_service import (
    sync_product_images,
)
from app.services.smartphone_normalization import (
    clean_marketplace_title,
)


logger = logging.getLogger(__name__)

class AcquisitionService:
    """Process normalized marketplace listing captures."""

    def __init__(
        self,
        repository: AcquisitionRepository | None = None,
    ) -> None:
        self.repository = (
            repository or AcquisitionRepository()
        )

    def ingest_listing(
        self,
        database_session: Session,
        payload: AcquisitionListingInput,
    ) -> AcquisitionListingResponse:
        """Create or update a listing and save its price capture."""

        platform = self.repository.get_platform_by_code(
            database_session,
            payload.platform_code,
        )

        if platform is None or not platform.is_active:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=(
                    "The requested marketplace platform "
                    "was not found or is inactive."
                ),
            )

        product_variant = (
            self.repository.get_product_variant(
                database_session,
                payload.product_variant_id,
            )
        )

        if product_variant is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="The requested product variant was not found.",
            )

        canonical_product = (
            product_variant.canonical_product
        )

        if (
            not product_variant.is_active
            or canonical_product is None
            or not canonical_product.is_active
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "The requested product or variant "
                    "is inactive."
                ),
            )

        if payload.currency != BASE_CURRENCY:
            payload = self._converted_to_pkr(
                database_session,
                payload,
            )

        existing_listing = (
            self.repository.get_listing(
                database_session,
                platform_id=platform.id,
                external_id=payload.external_id,
            )
        )

        if existing_listing is not None:
            existing_capture = (
                self.repository.get_price_history_capture(
                    database_session,
                    listing_id=existing_listing.id,
                    captured_at=payload.scraped_at,
                )
            )

            if existing_capture is not None:
                return AcquisitionListingResponse(
                    status="duplicate",
                    platform_code=payload.platform_code,
                    listing_id=existing_listing.id,
                    seller_id=existing_listing.seller_id,
                    price_history_id=existing_capture.id,
                    listing_created=False,
                    seller_created=False,
                    price_history_created=False,
                    alerts_triggered=0,
                    captured_at=existing_capture.captured_at,
                )

        seller = None
        seller_created = False

        try:
            if payload.seller is not None:
                seller = self.repository.get_seller(
                    database_session,
                    platform_id=platform.id,
                    external_seller_id=(
                        payload.seller.external_seller_id
                    ),
                    seller_name=payload.seller.name,
                )

                profile_url = (
                    str(payload.seller.profile_url)
                    if payload.seller.profile_url
                    else None
                )

                if seller is None:
                    seller = self.repository.create_seller(
                        database_session,
                        platform_id=platform.id,
                        external_seller_id=(
                            payload.seller.external_seller_id
                        ),
                        name=payload.seller.name,
                        profile_url=profile_url,
                        rating=payload.seller.rating,
                        review_count=(
                            payload.seller.review_count
                        ),
                        is_verified=(
                            payload.seller.is_verified
                        ),
                    )

                    seller_created = True
                else:
                    seller = self.repository.update_seller(
                        database_session,
                        seller,
                        external_seller_id=(
                            payload.seller.external_seller_id
                        ),
                        name=payload.seller.name,
                        profile_url=profile_url,
                        rating=payload.seller.rating,
                        review_count=(
                            payload.seller.review_count
                        ),
                        is_verified=(
                            payload.seller.is_verified
                        ),
                    )

            seller_id = (
                seller.id
                if seller is not None
                else None
            )

            listing_created = (
                existing_listing is None
            )

            # Daraz sellers put their store name and a stock code into every
            # title they publish. The catalog shows this text to shoppers, so
            # the listing is stored under the phone's own name.
            listing_title = clean_marketplace_title(
                payload.title,
                payload.seller.name if payload.seller is not None else None,
            )

            previous_price = (
                existing_listing.current_price
                if existing_listing is not None
                else None
            )

            if existing_listing is None:
                listing = self.repository.create_listing(
                    database_session,
                    platform_id=platform.id,
                    product_variant_id=(
                        payload.product_variant_id
                    ),
                    seller_id=seller_id,
                    external_id=payload.external_id,
                    title=listing_title,
                    product_url=str(
                        payload.product_url,
                    ),
                    current_price=payload.current_price,
                    original_price=(
                        payload.original_price
                    ),
                    currency=payload.currency,
                    rating=payload.rating,
                    review_count=payload.review_count,
                    warranty=payload.warranty,
                    is_available=payload.is_available,
                    raw_payload=payload.raw_payload,
                    scraped_at=payload.scraped_at,
                )
            else:
                listing = self.repository.update_listing(
                    database_session,
                    existing_listing,
                    product_variant_id=(
                        payload.product_variant_id
                    ),
                    seller_id=seller_id,
                    title=listing_title,
                    product_url=str(
                        payload.product_url,
                    ),
                    current_price=payload.current_price,
                    original_price=(
                        payload.original_price
                    ),
                    currency=payload.currency,
                    rating=payload.rating,
                    review_count=payload.review_count,
                    warranty=payload.warranty,
                    is_available=payload.is_available,
                    raw_payload=payload.raw_payload,
                    scraped_at=payload.scraped_at,
                )

            # The gallery is stored with the listing and seeds the canonical
            # product, which is what the catalog renders. A scrape that read
            # no image leaves the stored gallery alone rather than clearing
            # a product card that was already working.
            if payload.image_urls:
                sync_product_images(
                    database_session,
                    listing=listing,
                    canonical_product=canonical_product,
                    image_urls=payload.image_urls,
                    alt_text=listing_title,
                )
            else:
                logger.warning(
                    "Marketplace listing captured without images: "
                    "platform=%s external_id=%s listing_id=%s",
                    payload.platform_code,
                    payload.external_id,
                    listing.id,
                )

            (
                price_history,
                price_history_created,
            ) = self._record_price_observation(
                database_session,
                listing_id=listing.id,
                payload=payload,
            )

            price_changed = (
                previous_price is not None
                and previous_price != listing.current_price
            )

            if price_changed:
                logging.info(
                    "Marketplace price changed: platform=%s external_id=%s "
                    "listing_id=%s previous=%s current=%s",
                    payload.platform_code,
                    payload.external_id,
                    listing.id,
                    previous_price,
                    listing.current_price,
                )

            alerts_triggered = evaluate_price_alerts_for_capture(
                database_session,
                canonical_product_id=canonical_product.id,
                listing_id=listing.id,
                current_price=payload.current_price,
                currency=payload.currency,
                marketplace_name=platform.name,
            )
            competitor_alerts_triggered = (
                evaluate_competitor_risk_alerts(
                    database_session,
                    listing_id=listing.id,
                    competitor_price=payload.current_price,
                    currency=payload.currency,
                    marketplace_name=platform.name,
                )
            )

            database_session.commit()

            if alerts_triggered or competitor_alerts_triggered:
                # Email and Web Push are secondary channels dispatched
                # only after the price capture is durably committed, so a
                # transport failure can never roll back the observation.
                self._dispatch_queued_notifications(database_session)

            database_session.refresh(listing)
            database_session.refresh(price_history)

            if seller is not None:
                database_session.refresh(seller)

            return AcquisitionListingResponse(
                status=(
                    "created"
                    if listing_created
                    else "updated"
                ),
                platform_code=payload.platform_code,
                listing_id=listing.id,
                seller_id=(
                    seller.id
                    if seller is not None
                    else None
                ),
                price_history_id=price_history.id,
                listing_created=listing_created,
                seller_created=seller_created,
                price_history_created=price_history_created,
                price_changed=price_changed,
                previous_price=previous_price,
                alerts_triggered=alerts_triggered,
                competitor_alerts_triggered=(
                    competitor_alerts_triggered
                ),
                captured_at=price_history.captured_at,
            )

        except HTTPException:
            database_session.rollback()
            raise

        except Exception:
            database_session.rollback()
            raise

    def _record_price_observation(
        self,
        database_session: Session,
        *,
        listing_id: int,
        payload: AcquisitionListingInput,
    ) -> tuple[PriceHistory, bool]:
        """Store a price observation, collapsing unchanged repeats.

        Every genuine price move becomes its own historical point so the chart
        and the historical-low calculation see it. A repeat of the price
        already standing extends that observation's timestamp instead of
        adding a flat duplicate every twelve hours.
        """

        latest = self.repository.get_latest_price_history(
            database_session,
            listing_id=listing_id,
        )

        unchanged = (
            latest is not None
            and latest.price == payload.current_price
            and latest.original_price == payload.original_price
            and latest.currency == payload.currency
            and latest.is_available == payload.is_available
        )

        if unchanged:
            return (
                self.repository.touch_price_history(
                    database_session,
                    latest,
                    captured_at=payload.scraped_at,
                ),
                False,
            )

        price_history = self.repository.create_price_history(
            database_session,
            listing_id=listing_id,
            price=payload.current_price,
            original_price=payload.original_price,
            currency=payload.currency,
            is_available=payload.is_available,
            captured_at=payload.scraped_at,
        )

        logging.info(
            "Price history observation inserted: listing_id=%s price=%s "
            "available=%s captured_at=%s",
            listing_id,
            payload.current_price,
            payload.is_available,
            payload.scraped_at.isoformat(),
        )

        return price_history, True

    @staticmethod
    def _converted_to_pkr(
        database_session: Session,
        payload: AcquisitionListingInput,
    ) -> AcquisitionListingInput:
        """Store a foreign price in PKR; keep the original in raw_payload.

        Every comparison, alert and history row works in PKR, so a listing
        is only accepted when a fresh stored rate exists. No rate, no
        guess: the capture is rejected as an unsupported currency.
        """

        on = payload.scraped_at.date()
        current = to_pkr(database_session, payload.current_price, payload.currency, on)

        if current is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"No {payload.currency} to PKR rate from the last "
                    "7 days is stored, so this currency cannot be compared."
                ),
            )

        original = (
            to_pkr(database_session, payload.original_price, payload.currency, on)
            if payload.original_price is not None
            else None
        )
        conversion = current.as_metadata()
        if payload.original_price is not None:
            conversion["source_original_amount"] = str(payload.original_price)

        return payload.model_copy(
            update={
                "current_price": current.amount_pkr,
                "original_price": original.amount_pkr if original else None,
                "currency": BASE_CURRENCY,
                "raw_payload": {**payload.raw_payload, "currency_conversion": conversion},
            },
        )

    @staticmethod
    def _dispatch_queued_notifications(
        database_session: Session,
    ) -> None:
        """Flush the notification outbox without failing the ingestion."""

        try:
            dispatch_pending_deliveries(database_session)

        except Exception:  # noqa: BLE001 - delivery must stay secondary
            database_session.rollback()

            logger.exception(
                "notification.outbox.dispatch_failed",
            )

    @staticmethod
    def _http_error_code(error: HTTPException) -> str:
        detail = str(error.detail).lower()
        if "platform" in detail:
            return "platform_unavailable"
        if "variant" in detail and "not found" in detail:
            return "product_variant_not_found"
        if "inactive" in detail:
            return "product_inactive"
        if "currency" in detail:
            return "unsupported_currency"
        return "listing_ingestion_rejected"

    def ingest_bulk(
        self,
        database_session: Session,
        payload: AcquisitionBulkInput,
    ) -> AcquisitionBulkResponse:
        """Process each item independently through the single-item service."""

        results: list[AcquisitionBulkItemResponse] = []
        succeeded = duplicates = rejected = failed = 0

        for index, raw_item in enumerate(payload.items):
            platform_code = raw_item.get("platform_code")
            external_id = raw_item.get("external_id")
            safe_platform = (
                platform_code
                if platform_code in get_args(PlatformCode)
                else None
            )
            safe_external_id = (
                str(external_id)[:150]
                if external_id is not None
                else None
            )

            try:
                item = AcquisitionListingInput.model_validate(raw_item)
            except ValidationError as error:
                database_session.rollback()
                rejected += 1
                validation_errors = [
                    {
                        "field": ".".join(
                            str(part)
                            for part in issue["loc"]
                        ),
                        "message": str(issue["msg"]),
                        "type": str(issue["type"]),
                    }
                    for issue in error.errors(
                        include_url=False,
                    )[:10]
                ]
                readable_errors = "; ".join(
                    f"{issue['field']}: {issue['message']}"
                    for issue in validation_errors
                )
                results.append(
                    AcquisitionBulkItemResponse(
                        index=index,
                        status="rejected",
                        platform_code=safe_platform,
                        external_id=safe_external_id,
                        error_code="invalid_listing_data",
                        error_stage="validation",
                        message=(
                            "Listing validation failed: "
                            f"{readable_errors}"
                        )[:500],
                        validation_errors=validation_errors,
                    )
                )
                continue

            try:
                result = self.ingest_listing(database_session, item)
            except HTTPException as error:
                database_session.rollback()
                failed += 1
                results.append(
                    AcquisitionBulkItemResponse(
                        index=index,
                        status="failed",
                        platform_code=item.platform_code,
                        external_id=item.external_id,
                        error_code=self._http_error_code(error),
                        error_stage="ingestion",
                        message=str(error.detail),
                    )
                )
                continue
            except Exception:
                database_session.rollback()
                failed += 1
                results.append(
                    AcquisitionBulkItemResponse(
                        index=index,
                        status="failed",
                        platform_code=item.platform_code,
                        external_id=item.external_id,
                        error_code="listing_ingestion_failed",
                        error_stage="ingestion",
                        message="Listing ingestion failed unexpectedly.",
                    )
                )
                continue

            if result.status == "duplicate":
                duplicates += 1
            else:
                succeeded += 1
            results.append(
                AcquisitionBulkItemResponse(
                    index=index,
                    status=result.status,
                    platform_code=result.platform_code,
                    external_id=item.external_id,
                    listing_id=result.listing_id,
                    price_history_id=result.price_history_id,
                    price_history_created=result.price_history_created,
                    price_changed=result.price_changed,
                    alerts_triggered=result.alerts_triggered,
                    competitor_alerts_triggered=(
                        result.competitor_alerts_triggered
                    ),
                )
            )

        return AcquisitionBulkResponse(
            received=len(payload.items),
            succeeded=succeeded,
            duplicates=duplicates,
            rejected=rejected,
            failed=failed,
            results=results,
        )
