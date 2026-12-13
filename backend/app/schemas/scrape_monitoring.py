"""Contracts for authenticated scraper run monitoring."""

from datetime import datetime
import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


# Marketplaces, plus guide sites that are crawled and monitored the same
# way although they have no listings.
PlatformCode = Literal[
    "daraz", "priceoye", "shophive", "whatmobile", "friendshome", "jalal", "telemart"
]
TriggerType = Literal["manual", "on_demand", "scheduler", "test"]
RunStatus = Literal["running", "completed", "partial", "failed"]
ErrorStage = Literal[
    "fetch",
    "parse",
    "validation",
    "matching",
    "delivery",
    "ingestion",
]
ErrorOutcome = Literal["rejected", "failed"]


class ScrapeRunStartInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    platform: PlatformCode
    spider_name: str = Field(min_length=1, max_length=100)
    trigger_type: TriggerType = "manual"
    parser_version: str = Field(min_length=1, max_length=50)
    # The catalogue category the crawl covers. A complete crawl retires
    # only that category's listings it did not see. Absent: smartphones.
    category: str | None = Field(default=None, max_length=50)

    @field_validator("category")
    @classmethod
    def category_is_known(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None

        from app.services.category_profiles import profile_for

        return profile_for(value).slug


_PROXY_PASSWORD = re.compile(r"//([^:/@\s]+):[^@\s]*@")


class ProxyStat(BaseModel):
    """What one proxy did during a run. The address never carries a password."""

    model_config = ConfigDict(extra="ignore")

    id: str = Field(max_length=20)
    proxy: str = Field(max_length=200)
    state: Literal["healthy", "resting", "disabled"]
    requests: int = Field(ge=0)
    successes: int = Field(ge=0)
    failures: int = Field(ge=0)
    blocks: int = Field(ge=0)
    avg_latency_ms: int | None = Field(default=None, ge=0)
    blocked_stores: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("proxy")
    @classmethod
    def hide_password(cls, value: str) -> str:
        # The scraper masks it already; a password must still never be stored.
        return _PROXY_PASSWORD.sub(r"//\1:***@", value)


class ScrapeRunFinishInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    crawl_succeeded: bool
    # True only when the spider walked the marketplace catalogue to its
    # end without losing a page, which is what entitles VEXTRO to treat a
    # listing the crawl did not see as no longer on sale.
    full_crawl: bool = False
    items_discovered: int = Field(ge=0)
    items_ingested: int = Field(ge=0)
    items_rejected: int = Field(ge=0)
    items_failed: int = Field(ge=0)
    error_count: int = Field(ge=0)
    products_created: int = Field(default=0, ge=0)
    listings_created: int = Field(default=0, ge=0)
    listings_updated: int = Field(default=0, ge=0)
    price_changes: int = Field(default=0, ge=0)
    reviews_added: int = Field(default=0, ge=0)
    error_summary: str | None = Field(default=None, max_length=500)
    proxy_stats: list[ProxyStat] | None = Field(default=None, max_length=50)


class ScrapeErrorInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    outcome: ErrorOutcome
    item_discovered: bool = True
    external_listing_id: str | None = Field(default=None, max_length=150)
    product_url: str | None = Field(default=None, max_length=2000)
    error_type: str = Field(
        min_length=1,
        max_length=80,
        pattern=r"^[a-z][a-z0-9_]*$",
    )
    error_stage: ErrorStage
    message: str = Field(min_length=1, max_length=500)
    raw_value: str | None = Field(default=None, max_length=500)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("metadata")
    @classmethod
    def bound_metadata(cls, value: dict[str, Any]) -> dict[str, Any]:
        """Keep monitoring metadata deliberately small."""

        if len(value) > 20:
            raise ValueError("metadata must contain at most 20 fields")
        try:
            serialized = json.dumps(value, default=str)
        except (TypeError, ValueError) as exc:
            raise ValueError("metadata must be JSON serializable") from exc
        if len(serialized) > 4000:
            raise ValueError("metadata must not exceed 4000 characters")
        return value


class ScrapeErrorResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    scrape_run_id: int
    external_listing_id: str | None
    product_url: str | None
    error_type: str
    error_stage: ErrorStage
    message: str
    raw_value: str | None
    error_metadata: dict[str, Any]
    created_at: datetime


class ScrapeRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    platform: PlatformCode
    spider_name: str
    category: str | None = None
    status: RunStatus
    started_at: datetime
    finished_at: datetime | None
    items_discovered: int
    items_ingested: int
    items_rejected: int
    items_failed: int
    error_count: int
    products_created: int
    listings_created: int
    listings_updated: int
    price_changes: int
    reviews_added: int
    error_summary: str | None
    proxy_stats: list[ProxyStat] | None = None
    trigger_type: TriggerType
    parser_version: str
    created_at: datetime
    updated_at: datetime


class ScrapeRunDetailResponse(ScrapeRunResponse):
    errors: list[ScrapeErrorResponse] = Field(default_factory=list)
