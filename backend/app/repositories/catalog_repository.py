from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.models.brand import Brand
from app.models.canonical_product import CanonicalProduct
from app.models.category import Category
from app.models.platform import Platform
from sqlalchemy import func, select

def list_active_categories(
    database_session: Session,
) -> Sequence[Category]:
    """Return all active categories in alphabetical order."""

    statement = (
        select(Category)
        .where(Category.is_active.is_(True))
        .order_by(Category.name.asc())
    )

    return database_session.scalars(
        statement
    ).all()



def count_active_products_by_category(
    database_session: Session,
) -> dict[int, int]:
    """Return each category's active products, keyed by category id.

    Counted the way the product list filters: asking for a parent such as
    Home Appliances also returns the products of the categories directly
    under it, so a parent's count includes theirs.
    """

    is_active = CanonicalProduct.is_active.is_(True)

    direct = (
        select(CanonicalProduct.category_id, func.count(CanonicalProduct.id))
        .where(is_active)
        .group_by(CanonicalProduct.category_id)
    )
    under_children = (
        select(Category.parent_id, func.count(CanonicalProduct.id))
        .join(CanonicalProduct, CanonicalProduct.category_id == Category.id)
        .where(is_active, Category.parent_id.is_not(None))
        .group_by(Category.parent_id)
    )

    counts: dict[int, int] = {}
    for statement in (direct, under_children):
        for category_id, count in database_session.execute(statement):
            counts[category_id] = counts.get(category_id, 0) + count

    return counts

def list_active_brands(
    database_session: Session,
) -> Sequence[Brand]:
    """Return all active brands in alphabetical order."""

    statement = (
        select(Brand)
        .where(Brand.is_active.is_(True))
        .order_by(
            func.lower(Brand.name).asc(),
            Brand.id.asc(),
    )
    )

    return database_session.scalars(
        statement
    ).all()


def list_active_platforms(
    database_session: Session,
) -> Sequence[Platform]:
    """Return all active marketplaces."""

    statement = (
        select(Platform)
        .where(Platform.is_active.is_(True))
        .order_by(Platform.id.asc())
    )

    return database_session.scalars(
        statement
    ).all()