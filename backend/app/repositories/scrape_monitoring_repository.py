"""Database operations for durable scraper execution monitoring."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from app.models.canonical_product import CanonicalProduct
from app.models.category import Category
from app.models.platform import Platform
from app.models.product_listing import ProductListing
from app.models.product_variant import ProductVariant
from app.models.scrape_error import ScrapeError
from app.models.scrape_run import ScrapeRun


class ScrapeMonitoringRepository:
    @staticmethod
    def create_run(
        database_session: Session,
        *,
        platform: str,
        spider_name: str,
        trigger_type: str,
        parser_version: str,
        category: str | None = None,
    ) -> ScrapeRun:
        run = ScrapeRun(
            platform=platform,
            spider_name=spider_name,
            status="running",
            trigger_type=trigger_type,
            parser_version=parser_version,
            category=category,
        )
        database_session.add(run)
        database_session.flush()
        return run

    @staticmethod
    def get_run(
        database_session: Session,
        run_id: int,
        *,
        with_errors: bool = False,
        for_update: bool = False,
    ) -> ScrapeRun | None:
        statement = select(ScrapeRun).where(ScrapeRun.id == run_id)
        if with_errors:
            statement = statement.options(selectinload(ScrapeRun.errors))
        if for_update:
            statement = statement.with_for_update()
        return database_session.scalar(statement)

    @staticmethod
    def recent_completed_item_counts(
        database_session: Session,
        run: ScrapeRun,
        *,
        limit: int,
    ) -> list[int]:
        """Items found by the same spider's last completed full runs."""

        return list(
            database_session.scalars(
                select(ScrapeRun.items_discovered)
                .where(
                    ScrapeRun.id != run.id,
                    ScrapeRun.spider_name == run.spider_name,
                    ScrapeRun.status == "completed",
                    ScrapeRun.trigger_type.in_(("scheduler", "manual")),
                    ScrapeRun.items_discovered > 0,
                )
                .order_by(ScrapeRun.started_at.desc())
                .limit(limit)
            )
        )

    @staticmethod
    def list_stale_running_runs(
        database_session: Session,
        *,
        started_before: datetime,
        platform: str | None = None,
    ) -> list[ScrapeRun]:
        """Return runs still marked running long after they started.

        A crawl that is killed, crashes or loses the backend never reports
        completion, so its row stays "running" forever and the operations
        dashboard keeps showing a crawl that stopped weeks ago.
        """

        statement = select(ScrapeRun).where(
            ScrapeRun.status == "running",
            ScrapeRun.started_at < started_before,
        )

        if platform is not None:
            statement = statement.where(ScrapeRun.platform == platform)

        return list(
            database_session.scalars(
                statement.order_by(ScrapeRun.id)
            )
        )

    @staticmethod
    def _in_category(category_slug: str):
        """Listings whose product belongs to one catalogue category."""

        slugs = (
            ("mobile-phones", "smartphones")
            if category_slug == "mobile-phones"
            else (category_slug,)
        )

        return ProductListing.product_variant_id.in_(
            select(ProductVariant.id)
            .join(
                CanonicalProduct,
                CanonicalProduct.id == ProductVariant.canonical_product_id,
            )
            .join(Category, Category.id == CanonicalProduct.category_id)
            .where(Category.slug.in_(slugs))
        )

    @classmethod
    def count_platform_listings(
        cls,
        database_session: Session,
        *,
        platform_code: str,
        seen_since: datetime,
        category_slug: str = "mobile-phones",
    ) -> tuple[int, int]:
        """Return ``(seen, unseen_available)`` listings for one platform.

        ``seen`` counts listings a crawl refreshed since ``seen_since``;
        ``unseen_available`` counts listings still marked on sale that the
        crawl did not come across.
        """

        platform_id = select(Platform.id).where(
            Platform.code == platform_code
        ).scalar_subquery()

        in_category = cls._in_category(category_slug)

        seen = database_session.scalar(
            select(func.count(ProductListing.id)).where(
                ProductListing.platform_id == platform_id,
                ProductListing.last_seen_at >= seen_since,
                in_category,
            )
        )
        unseen_available = database_session.scalar(
            select(func.count(ProductListing.id)).where(
                ProductListing.platform_id == platform_id,
                ProductListing.last_seen_at < seen_since,
                ProductListing.is_available.is_(True),
                in_category,
            )
        )

        return int(seen or 0), int(unseen_available or 0)

    @classmethod
    def mark_unseen_listings_unavailable(
        cls,
        database_session: Session,
        *,
        platform_code: str,
        seen_since: datetime,
        category_slug: str = "mobile-phones",
    ) -> int:
        """Mark listings a complete crawl did not see as not on sale."""

        platform_id = select(Platform.id).where(
            Platform.code == platform_code
        ).scalar_subquery()

        result = database_session.execute(
            update(ProductListing)
            .where(
                ProductListing.platform_id == platform_id,
                ProductListing.last_seen_at < seen_since,
                ProductListing.is_available.is_(True),
                cls._in_category(category_slug),
            )
            .values(is_available=False)
            .execution_options(synchronize_session=False)
        )

        return int(result.rowcount or 0)

    @staticmethod
    def record_ingested_item(run: ScrapeRun) -> None:
        run.items_discovered += 1
        run.items_ingested += 1

    @staticmethod
    def create_error(
        database_session: Session,
        run: ScrapeRun,
        *,
        outcome: str,
        item_discovered: bool,
        external_listing_id: str | None,
        product_url: str | None,
        error_type: str,
        error_stage: str,
        message: str,
        raw_value: str | None,
        error_metadata: dict[str, Any],
    ) -> ScrapeError:
        if item_discovered:
            run.items_discovered += 1
        if outcome == "rejected":
            run.items_rejected += 1
        else:
            run.items_failed += 1
        run.error_count += 1

        error = ScrapeError(
            scrape_run_id=run.id,
            external_listing_id=external_listing_id,
            product_url=product_url,
            error_type=error_type,
            error_stage=error_stage,
            message=message,
            raw_value=raw_value,
            error_metadata=error_metadata,
        )
        database_session.add(error)
        database_session.flush()
        return error

    @staticmethod
    def finalize_run(
        run: ScrapeRun,
        *,
        status: str,
        items_discovered: int,
        items_ingested: int,
        items_rejected: int,
        items_failed: int,
        error_count: int,
        products_created: int = 0,
        listings_created: int = 0,
        listings_updated: int = 0,
        price_changes: int = 0,
        reviews_added: int = 0,
        error_summary: str | None = None,
        proxy_stats: list[dict] | None = None,
    ) -> None:
        run.status = status
        run.finished_at = datetime.now(UTC)
        run.items_discovered = max(run.items_discovered, items_discovered)
        run.items_ingested = max(run.items_ingested, items_ingested)
        run.items_rejected = max(run.items_rejected, items_rejected)
        run.items_failed = max(run.items_failed, items_failed)
        run.error_count = max(run.error_count, error_count)
        run.products_created = max(run.products_created, products_created)
        run.listings_created = max(run.listings_created, listings_created)
        run.listings_updated = max(run.listings_updated, listings_updated)
        run.price_changes = max(run.price_changes, price_changes)
        run.reviews_added = max(run.reviews_added, reviews_added)
        run.error_summary = error_summary
        if proxy_stats is not None:
            run.proxy_stats = proxy_stats

    @staticmethod
    def list_runs(
        database_session: Session,
        *,
        limit: int,
    ) -> list[ScrapeRun]:
        statement = (
            select(ScrapeRun)
            .order_by(ScrapeRun.started_at.desc(), ScrapeRun.id.desc())
            .limit(limit)
        )
        return list(database_session.scalars(statement).all())
