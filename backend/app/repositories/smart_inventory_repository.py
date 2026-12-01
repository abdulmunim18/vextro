"""Read existing SME sales for one business product.

This does not create a table. `business_products` already stores stock_level
and reorder_level. `sales_records` already stores sale_date and quantity.
Lead time is not a column, so this query does not select one.
"""

from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.sales_import import SalesImport
from app.models.sales_record import SalesRecord


def sales_for_business_product_statement(
    organization_id: int,
    business_product_id: int,
):
    """Sales rows for one product, limited to imports from that organization.

    Imports reject future dates. An older saved one is left out here, because
    it would stretch the sales period and lower the average demand.
    """

    today = datetime.now(settings.digest_zoneinfo).date()

    return (
        select(SalesRecord.sale_date, SalesRecord.quantity)
        .join(SalesImport, SalesImport.id == SalesRecord.sales_import_id)
        .where(
            SalesImport.organization_id == organization_id,
            SalesRecord.business_product_id == business_product_id,
            SalesRecord.sale_date <= today,
        )
        .order_by(SalesRecord.sale_date.asc(), SalesRecord.id.asc())
    )


def list_sales_for_business_product(
    database_session: Session,
    *,
    organization_id: int,
    business_product_id: int,
) -> list[tuple[date, int]]:
    """Return the accepted sale dates and quantities for one product."""

    rows = database_session.execute(
        sales_for_business_product_statement(
            organization_id,
            business_product_id,
        )
    ).all()
    return [(row.sale_date, int(row.quantity)) for row in rows]
