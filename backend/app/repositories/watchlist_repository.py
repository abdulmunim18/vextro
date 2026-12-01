from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.canonical_product import CanonicalProduct
from app.models.consumer_watchlist_item import ConsumerWatchlistItem


def get_active_product(
    database_session: Session,
    product_id: int,
) -> CanonicalProduct | None:
    """Return an active product that may be saved."""

    return database_session.scalar(
        select(CanonicalProduct)
        .options(selectinload(CanonicalProduct.images))
        .where(
            CanonicalProduct.id == product_id,
            CanonicalProduct.is_active.is_(True),
        )
    )


def list_user_watchlist(
    database_session: Session,
    user_id: int,
) -> list[ConsumerWatchlistItem]:
    """Return saved products for one consumer, newest first."""

    statement = (
        select(ConsumerWatchlistItem)
        .options(
            selectinload(ConsumerWatchlistItem.product).selectinload(
                CanonicalProduct.images
            )
        )
        .where(ConsumerWatchlistItem.user_id == user_id)
        .order_by(
            ConsumerWatchlistItem.created_at.desc(),
            ConsumerWatchlistItem.id.desc(),
        )
    )
    return list(database_session.scalars(statement).all())


def get_user_watchlist_item(
    database_session: Session,
    *,
    user_id: int,
    product_id: int,
) -> ConsumerWatchlistItem | None:
    """Return a saved product only when it belongs to the user."""

    statement = (
        select(ConsumerWatchlistItem)
        .options(
            selectinload(ConsumerWatchlistItem.product).selectinload(
                CanonicalProduct.images
            )
        )
        .where(
            ConsumerWatchlistItem.user_id == user_id,
            ConsumerWatchlistItem.canonical_product_id == product_id,
        )
    )
    return database_session.scalar(statement)


def create_watchlist_item(
    database_session: Session,
    *,
    user_id: int,
    product: CanonicalProduct,
) -> ConsumerWatchlistItem:
    """Stage one new watchlist item."""

    item = ConsumerWatchlistItem(
        user_id=user_id,
        canonical_product_id=product.id,
        product=product,
    )
    database_session.add(item)
    return item


def delete_watchlist_item(
    database_session: Session,
    item: ConsumerWatchlistItem,
) -> None:
    """Stage removal of one saved product."""

    database_session.delete(item)
