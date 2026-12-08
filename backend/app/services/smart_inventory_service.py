"""Inventory advice for an SME product the caller is allowed to see.

Stock comes from business_products.stock_level unless the request supplies
another quantity. Lead time stays on the request because the table has no
lead-time column. The stored reorder_level is returned and is not updated.
"""

import sys
from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import settings
from app.repositories.smart_inventory_repository import list_sales_for_business_product
from app.services.sme_service import SMEService

ML_ROOT = Path(__file__).resolve().parents[3] / "ml"
if str(ML_ROOT) not in sys.path:
    sys.path.insert(0, str(ML_ROOT))

from demand_forecasting.service import InventoryServiceError, advise_inventory

__all__ = [
    "InventoryServiceError",
    "advise_for_organization",
    "advise_inventory",
]

sme_service = SMEService()


def advise_for_organization(
    database_session: Session,
    *,
    user_id: int,
    organization_id: int,
    product_id: int,
    lead_time_days: float,
    current_stock: float | None = None,
    service_level: float = 0.95,
    planning_days: int = 7,
    on_order: float = 0.0,
    horizon_days: int = 30,
    gap_policy: str = "zero_inside_own_window",
) -> dict[str, object]:
    """Advise on one product after the existing organization access check."""

    product = sme_service.read_business_product(
        database_session,
        organization_id=organization_id,
        product_id=product_id,
        user_id=user_id,
    )
    rows = list_sales_for_business_product(
        database_session,
        organization_id=organization_id,
        business_product_id=product_id,
    )
    if not rows:
        raise InventoryServiceError("This product has no sales records.")
    sales = [{"sale_date": sale_date, "quantity": quantity} for sale_date, quantity in rows]
    uses_stored_stock = current_stock is None
    return advise_inventory(
        product_id,
        sales=sales,
        current_stock=product.stock_level if uses_stored_stock else current_stock,
        lead_time_days=lead_time_days,
        service_level=service_level,
        planning_days=planning_days,
        on_order=on_order,
        horizon_days=horizon_days,
        forecast_method="auto",
        as_of=datetime.now(settings.digest_zoneinfo).date(),
        gap_policy=gap_policy,
        demand_series_label="sales_records",
        stock_source="business_products.stock_level" if uses_stored_stock else "request",
        stored_reorder_level=product.reorder_level,
        is_active=product.is_active,
    )
