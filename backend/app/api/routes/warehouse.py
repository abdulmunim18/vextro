from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies.roles import admin_only
from app.core.database import get_db
from app.models.canonical_product import CanonicalProduct
from app.models.platform import Platform
from app.models.price_history import PriceHistory
from app.models.product_image import ProductImage
from app.models.product_listing import ProductListing
from app.models.product_variant import ProductVariant
from app.models.scrape_run import ScrapeRun

# Only the admin panel uses these routes, and some of them change scrape runs.
router = APIRouter(
    prefix="/warehouse",
    tags=["Data Warehouse & Monitoring"],
    dependencies=[Depends(admin_only)],
)


# --- Schemas ---

class ScrapeRunStartPayload(BaseModel):
    platform: str = Field(..., description="Marketplace name: Daraz, PriceOye, Shophive, Friends Home, Jalal or Telemart")
    triggered_by: str = Field(default="MANUAL", description="SCHEDULED, MANUAL, ON_DEMAND, or PIPELINE")


class ScrapeRunFinishPayload(BaseModel):
    status: str = Field(..., description="SUCCESS, FAILED, or CANCELLED")
    items_scraped: int = Field(default=0, ge=0)
    items_failed: int = Field(default=0, ge=0)
    error_message: str | None = Field(default=None)


class ScrapeRunResponse(BaseModel):
    id: int
    platform: str
    status: str
    triggered_by: str
    items_scraped: int
    items_failed: int
    error_message: str | None
    started_at: datetime
    finished_at: datetime | None
    spider_name: str | None = None
    proxy_stats: list[dict[str, Any]] | None = None


class ProxyPoolResponse(BaseModel):
    """The proxy pool as the most recent proxied run saw it."""

    run_id: int | None
    spider_name: str | None
    finished_at: datetime | None
    proxied_runs_last_7_days: int
    proxies: list[dict[str, Any]]
    total: int
    healthy: int
    requests: int
    successes: int
    blocks: int
    failures: int


class WarehouseMetricsResponse(BaseModel):
    canonical_products_count: int
    product_variants_count: int
    product_listings_count: int
    price_history_observations_count: int
    total_scrape_runs_count: int
    platform_summary: list[dict[str, Any]]
    data_health: dict[str, Any]


class AuditReportResponse(BaseModel):
    audit_timestamp: datetime
    total_canonical_products: int
    total_listings: int
    unlinked_listings_count: int
    missing_image_listings_count: int
    listings_without_price_history_count: int
    stale_available_listings_count: int
    hours_since_scheduler_run: float | None
    health_score_percentage: float
    status: str


def _serialize_scrape_run(run: ScrapeRun) -> dict[str, Any]:
    """Expose the warehouse UI contract from the canonical scrape-run model."""

    status_labels = {
        "running": "RUNNING",
        "completed": "SUCCESS",
        "partial": "PARTIAL",
        "failed": "FAILED",
    }
    return {
        "id": run.id,
        "platform": run.platform,
        "status": status_labels.get(run.status, run.status.upper()),
        "triggered_by": run.trigger_type.upper(),
        "items_scraped": run.items_discovered,
        "items_failed": run.items_failed,
        "error_message": run.error_summary,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "spider_name": run.spider_name,
        "proxy_stats": run.proxy_stats,
    }


# --- Endpoints ---

@router.post("/scrape-runs/start", response_model=ScrapeRunResponse, status_code=status.HTTP_201_CREATED)
def start_scrape_run(
    payload: ScrapeRunStartPayload,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Register the start of a scraper execution run."""
    normalized_platform = next(
        (
            code
            for code in ("priceoye", "daraz", "shophive", "friendshome", "jalal", "telemart")
            if payload.platform.strip().lower().startswith(code)
        ),
        None,
    )
    if normalized_platform is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Platform must be Daraz, PriceOye, Shophive, Friends Home, Jalal or Telemart.",
        )

    trigger_type = payload.triggered_by.strip().lower()
    trigger_aliases = {
        "scheduled": "scheduler",
        "pipeline": "scheduler",
    }
    trigger_type = trigger_aliases.get(trigger_type, trigger_type)
    if trigger_type not in {"manual", "on_demand", "scheduler", "test"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Trigger type must be manual, on_demand, scheduler, or test.",
        )

    run = ScrapeRun(
        platform=normalized_platform,
        spider_name=f"{normalized_platform}_spider",
        status="running",
        trigger_type=trigger_type,
        parser_version="warehouse-api-v1",
        items_discovered=0,
        items_failed=0,
        started_at=datetime.now(timezone.utc),
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    response = _serialize_scrape_run(run)
    response["platform"] = payload.platform
    return response


@router.post("/scrape-runs/{run_id}/finish", response_model=ScrapeRunResponse)
def finish_scrape_run(
    run_id: int,
    payload: ScrapeRunFinishPayload,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Mark a scrape run complete with final counts and status."""
    run = db.get(ScrapeRun, run_id)
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Scrape run ID {run_id} not found.",
        )

    status_aliases = {
        "success": "completed",
        "cancelled": "failed",
    }
    normalized_status = status_aliases.get(
        payload.status.strip().lower(), payload.status.strip().lower()
    )
    if normalized_status not in {"completed", "partial", "failed"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Status must be success, completed, partial, or failed.",
        )

    run.status = normalized_status
    run.items_discovered = payload.items_scraped
    run.items_ingested = max(payload.items_scraped - payload.items_failed, 0)
    run.items_failed = payload.items_failed
    run.error_count = 1 if payload.error_message else 0
    run.finished_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(run)
    return _serialize_scrape_run(run)


@router.get("/scrape-runs", response_model=list[ScrapeRunResponse])
def list_scrape_runs(
    platform: str | None = Query(None, description="Filter by platform name"),
    status_filter: str | None = Query(None, alias="status", description="Filter by status"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    """Retrieve audit history log of past scraper execution runs."""
    stmt = select(ScrapeRun).order_by(ScrapeRun.started_at.desc())

    if platform:
        stmt = stmt.where(ScrapeRun.platform.ilike(platform))
    if status_filter:
        stmt = stmt.where(ScrapeRun.status.ilike(status_filter))

    stmt = stmt.limit(limit).offset(offset)
    return [
        _serialize_scrape_run(run)
        for run in db.scalars(stmt).all()
    ]



def summarize_proxy_pool(run: ScrapeRun | None, proxied_runs_last_7_days: int) -> dict[str, Any]:
    """Totals for the admin panel from one run's per-proxy numbers."""

    proxies = list(run.proxy_stats or []) if run else []
    return {
        "run_id": run.id if run else None,
        "spider_name": run.spider_name if run else None,
        "finished_at": run.finished_at if run else None,
        "proxied_runs_last_7_days": proxied_runs_last_7_days,
        "proxies": proxies,
        "total": len(proxies),
        "healthy": sum(1 for proxy in proxies if proxy.get("state") == "healthy"),
        "requests": sum(int(proxy.get("requests") or 0) for proxy in proxies),
        "successes": sum(int(proxy.get("successes") or 0) for proxy in proxies),
        "blocks": sum(int(proxy.get("blocks") or 0) for proxy in proxies),
        "failures": sum(int(proxy.get("failures") or 0) for proxy in proxies),
    }


@router.get("/proxy-pool", response_model=ProxyPoolResponse)
def get_proxy_pool(db: Session = Depends(get_db)) -> dict[str, Any]:
    """The latest finished run that went out through the proxy pool."""

    proxied = ScrapeRun.proxy_stats.is_not(None)
    latest = db.scalars(
        select(ScrapeRun)
        .where(proxied, ScrapeRun.finished_at.is_not(None))
        .order_by(ScrapeRun.finished_at.desc())
        .limit(1)
    ).first()
    week_ago = datetime.now(timezone.utc) - timedelta(days=7)
    recent = db.scalar(
        select(func.count()).select_from(ScrapeRun).where(proxied, ScrapeRun.started_at >= week_ago)
    )
    return summarize_proxy_pool(latest, int(recent or 0))


STALE_AFTER_DAYS = 3
SCHEDULER_IDLE_HOURS = 24
SCHEDULER_IDLE_PENALTY = 10.0


def compute_health_score(
    *,
    total_listings: int,
    issue_count: int,
    hours_since_scheduler_run: float | None,
) -> float:
    """Share of listings without a problem, minus a fixed penalty when the
    scheduler has not started a crawl for SCHEDULER_IDLE_HOURS (or never).

    Problems counted per listing: no image, no price history, no variant
    link, and (for listings still shown as available) not seen by any crawl
    for STALE_AFTER_DAYS. Data that is complete but old is not healthy.
    """

    score = 100.0 - (issue_count / max(total_listings, 1) * 100.0)

    if hours_since_scheduler_run is None or hours_since_scheduler_run > SCHEDULER_IDLE_HOURS:
        score -= SCHEDULER_IDLE_PENALTY

    return round(min(100.0, max(0.0, score)), 1)


def freshness_snapshot(db: Session, now: datetime | None = None) -> dict[str, Any]:
    """Stale available listings and the age of the last scheduled crawl."""

    now = now or datetime.now(timezone.utc)
    stale = db.scalar(
        select(func.count(ProductListing.id)).where(
            ProductListing.is_available.is_(True),
            ProductListing.last_seen_at < now - timedelta(days=STALE_AFTER_DAYS),
        )
    ) or 0
    last_scheduled = db.scalar(
        select(func.max(ScrapeRun.started_at)).where(ScrapeRun.trigger_type == "scheduler")
    )
    hours = (
        round((now - last_scheduled).total_seconds() / 3600, 1)
        if last_scheduled is not None
        else None
    )
    return {
        "stale_available_listings_count": stale,
        "stale_after_days": STALE_AFTER_DAYS,
        "last_scheduler_run_at": last_scheduled.isoformat() if last_scheduled else None,
        "hours_since_scheduler_run": hours,
        "scheduler_idle": hours is None or hours > SCHEDULER_IDLE_HOURS,
    }


def health_status(health_score: float) -> str:
    """Return the one status vocabulary both warehouse views report.

    The metrics card and the integrity audit used to grade the same score
    with different words, so one screen could call the warehouse degraded
    while the other called it healthy.
    """

    if health_score >= 90:
        return "EXCELLENT"

    if health_score >= 70:
        return "GOOD"

    return "NEEDS_ATTENTION"


@router.get("/metrics", response_model=WarehouseMetricsResponse)
def get_warehouse_metrics(
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Get high-level warehouse statistics, storage footprint, and system health status."""
    canonical_count = db.scalar(select(func.count(CanonicalProduct.id))) or 0
    variant_count = db.scalar(select(func.count(ProductVariant.id))) or 0
    listing_count = db.scalar(select(func.count(ProductListing.id))) or 0
    history_count = db.scalar(select(func.count(PriceHistory.id))) or 0
    scrape_run_count = db.scalar(select(func.count(ScrapeRun.id))) or 0

    # Platform summary
    platforms = db.scalars(select(Platform)).all()
    platform_summary = []

    for p in platforms:
        p_listings_count = db.scalar(
            select(func.count(ProductListing.id)).where(ProductListing.platform_id == p.id)
        ) or 0

        # Last scrape run for platform
        platform_code = (p.code or p.name).strip().lower()
        last_run = db.scalar(
            select(ScrapeRun)
            .where(func.lower(ScrapeRun.platform) == platform_code)
            .order_by(ScrapeRun.started_at.desc())
            .limit(1)
        )

        serialized_run = (
            _serialize_scrape_run(last_run)
            if last_run is not None
            else None
        )

        platform_summary.append({
            "id": p.id,
            "name": p.name,
            "code": p.code,
            "domain": p.base_url,
            "listings_count": p_listings_count,
            "last_scrape_at": last_run.started_at.isoformat() if last_run else None,
            "last_scrape_status": (
                serialized_run["status"] if serialized_run else "NO_RUNS"
            ),
            "last_scrape_items": last_run.items_discovered if last_run else 0,
            "last_scrape_error": last_run.error_summary if last_run else None,
        })

    # Data health metrics
    missing_images_count = db.scalar(
        select(func.count(ProductListing.id))
        .outerjoin(ProductImage, ProductImage.listing_id == ProductListing.id)
        .where(ProductImage.id.is_(None))
    ) or 0

    listings_no_history = db.scalar(
        select(func.count(ProductListing.id))
        .outerjoin(PriceHistory, PriceHistory.listing_id == ProductListing.id)
        .where(PriceHistory.id.is_(None))
    ) or 0

    freshness = freshness_snapshot(db)
    health_score = compute_health_score(
        total_listings=listing_count,
        issue_count=(
            missing_images_count
            + listings_no_history
            + freshness["stale_available_listings_count"]
        ),
        hours_since_scheduler_run=freshness["hours_since_scheduler_run"],
    )

    return {
        "canonical_products_count": canonical_count,
        "product_variants_count": variant_count,
        "product_listings_count": listing_count,
        "price_history_observations_count": history_count,
        "total_scrape_runs_count": scrape_run_count,
        "platform_summary": platform_summary,
        "data_health": {
            "health_score_percentage": health_score,
            "missing_images_count": missing_images_count,
            "listings_without_price_history_count": listings_no_history,
            **freshness,
            "status": health_status(health_score),
        },
    }


@router.post("/maintenance/audit", response_model=AuditReportResponse)
def run_warehouse_data_audit(
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Execute a data integrity audit scan over canonical products, listings, and price observations."""
    total_canonical = db.scalar(select(func.count(CanonicalProduct.id))) or 0
    total_listings = db.scalar(select(func.count(ProductListing.id))) or 0

    # Unlinked variants / listings check
    unlinked_listings = db.scalar(
        select(func.count(ProductListing.id))
        .where(ProductListing.product_variant_id.is_(None))
    ) or 0

    # Missing images
    missing_images = db.scalar(
        select(func.count(ProductListing.id))
        .outerjoin(ProductImage, ProductImage.listing_id == ProductListing.id)
        .where(ProductImage.id.is_(None))
    ) or 0


    # Missing price history
    no_history = db.scalar(
        select(func.count(ProductListing.id))
        .outerjoin(PriceHistory, PriceHistory.listing_id == ProductListing.id)
        .where(PriceHistory.id.is_(None))
    ) or 0

    freshness = freshness_snapshot(db)
    health_score = compute_health_score(
        total_listings=total_listings,
        issue_count=(
            unlinked_listings
            + missing_images
            + no_history
            + freshness["stale_available_listings_count"]
        ),
        hours_since_scheduler_run=freshness["hours_since_scheduler_run"],
    )

    return {
        "audit_timestamp": datetime.now(timezone.utc),
        "total_canonical_products": total_canonical,
        "total_listings": total_listings,
        "unlinked_listings_count": unlinked_listings,
        "missing_image_listings_count": missing_images,
        "listings_without_price_history_count": no_history,
        "stale_available_listings_count": freshness["stale_available_listings_count"],
        "hours_since_scheduler_run": freshness["hours_since_scheduler_run"],
        "health_score_percentage": health_score,
        "status": health_status(health_score),
    }
