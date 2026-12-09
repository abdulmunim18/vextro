from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from app.api.routes import ingest
from fastapi.middleware.cors import CORSMiddleware
from app.api.routes.product_catalog import router as product_catalog_router

from app.api.routes.health import router as health_router
from app.core.config import settings
from app.core.scheduler import (
    shutdown_notification_scheduler,
    start_notification_scheduler,
)
from app.core.scraper_supervisor import (
    scraper_scheduler_supervisor,
)

from app.api.routes.access import router as access_router

from app.api.routes.admin import router as admin_router
from app.api.routes.auth import router as auth_router
from app.api.routes.catalog import router as catalog_router
from app.api.routes.acquisition import router as acquisition_router
from app.api.routes.forecast_integration import router as forecast_integration_router
from app.api.routes.review_nlp import router as review_nlp_router
from app.api.routes.recommendations import (
    infer_router as recommendation_infer_router,
    public_router as recommendation_router,
)
from app.api.routes.smart_inventory import (
    infer_router as inventory_infer_router,
    sme_router as inventory_sme_router,
)
from app.api.routes.notifications import (
    router as notifications_router,
)
from app.api.routes.assistant import router as assistant_router
from app.api.routes.sme import router as sme_router
from app.api.routes.sme_dashboard import router as sme_dashboard_router
from app.api.routes.admin_catalog import (
    router as admin_catalog_router,
)
from app.api.routes.price_intelligence import (
    router as price_intelligence_router,
)
from app.api.routes.price_alerts import (
    router as price_alerts_router,
)
from app.api.routes.warehouse import router as warehouse_router
from app.api.routes.seller_trust import router as seller_trust_router
from app.api.routes.store_trust import router as store_trust_router
from app.api.routes.watchlist import router as watchlist_router
from app.api.routes.consumer_insights import (
    router as consumer_insights_router,
)

@asynccontextmanager
async def lifespan(
    _app: FastAPI,
) -> AsyncGenerator[None, None]:
    """Run both background workers for the life of the API.

    Two independent things attach to the application lifecycle:

    * the notification digest scheduler, an in-process APScheduler enabled by
      ``DIGEST_SCHEDULER_ENABLED``;
    * the smartphone crawl scheduler, a separate process enabled by
      ``SCRAPER_AUTOSTART_WITH_API``, which guards itself with an
      operating-system lock so ``uvicorn --reload`` and multi-worker runs
      cannot produce two of them.

    Both are opt-in and start independently, so neither feature's
    configuration can switch the other on or off.
    """

    start_notification_scheduler()
    scraper_scheduler_supervisor.start()

    try:
        yield
    finally:
        # Shut down in reverse order, and keep the two teardowns
        # independent: a failure stopping one must not leak the other.
        try:
            scraper_scheduler_supervisor.stop()
        finally:
            shutdown_notification_scheduler()


app = FastAPI(
    title=settings.app_name,
    description="AI-powered e-commerce market intelligence system",
    version=settings.app_version,
    debug=settings.app_debug,
    lifespan=lifespan,
    # The interactive API pages list every route; publish them only while
    # developing (APP_DEBUG=true).
    docs_url="/docs" if settings.app_debug else None,
    redoc_url="/redoc" if settings.app_debug else None,
    openapi_url="/openapi.json" if settings.app_debug else None,
)


# The API returns JSON only, so a browser never needs to run, frame or
# sniff anything it sends. The /docs pages load Swagger from a CDN and are
# left without the content policy.
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
API_CONTENT_SECURITY_POLICY = "default-src 'none'; frame-ancestors 'none'"
DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    if not request.url.path.startswith(DOCS_PATHS):
        response.headers.setdefault(
            "Content-Security-Policy", API_CONTENT_SECURITY_POLICY
        )
    if request.url.path.startswith("/api/v1/auth/"):
        # Tokens and profile data must not be kept in shared caches.
        response.headers.setdefault("Cache-Control", "no-store")
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(health_router)
app.include_router(auth_router)
app.include_router(access_router)
app.include_router(catalog_router)
app.include_router(product_catalog_router)
app.include_router(price_alerts_router)
app.include_router(price_intelligence_router)
app.include_router(ingest.router, prefix="/api/v1")
app.include_router(warehouse_router, prefix="/api/v1")
app.include_router(admin_router)
app.include_router(admin_catalog_router)
app.include_router(acquisition_router)
app.include_router(forecast_integration_router)
app.include_router(review_nlp_router)
app.include_router(recommendation_infer_router)
app.include_router(recommendation_router)
app.include_router(inventory_infer_router)
app.include_router(inventory_sme_router)
app.include_router(sme_router)
app.include_router(sme_dashboard_router)
app.include_router(notifications_router)
app.include_router(assistant_router)
app.include_router(seller_trust_router)
app.include_router(store_trust_router)
app.include_router(watchlist_router)
app.include_router(consumer_insights_router)

@app.get("/", tags=["Root"])
def root() -> dict[str, str]:
    return {
        "message": "Welcome to VEXTRO API",
    }
