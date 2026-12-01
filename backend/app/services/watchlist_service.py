from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.consumer_watchlist_item import ConsumerWatchlistItem
from app.repositories.product_catalog_repository import (
    get_product_listing_summaries,
)
from app.repositories.watchlist_repository import (
    create_watchlist_item,
    delete_watchlist_item,
    get_active_product,
    get_user_watchlist_item,
    list_user_watchlist,
)
from app.schemas.product_catalog import ProductListItemResponse
from app.schemas.watchlist import WatchlistItemResponse, WatchlistResponse


class WatchlistProductNotFoundError(Exception):
    """Raised when a requested catalog product cannot be saved."""


class WatchlistItemNotFoundError(Exception):
    """Raised when a saved product does not belong to the user."""


def _primary_image_url(product) -> str | None:
    primary = next(
        (image for image in product.images if image.is_primary),
        None,
    )
    if primary is None and product.images:
        primary = min(
            product.images,
            key=lambda image: (image.sort_order, image.id),
        )
    return primary.image_url if primary is not None else None


def _serialize_items(
    database_session: Session,
    items: list[ConsumerWatchlistItem],
) -> list[WatchlistItemResponse]:
    product_ids = [item.canonical_product_id for item in items]
    summaries = get_product_listing_summaries(database_session, product_ids)
    response: list[WatchlistItemResponse] = []

    for item in items:
        summary = summaries.get(item.canonical_product_id, {}).copy()
        summary["primary_image_url"] = _primary_image_url(item.product)
        base_product = ProductListItemResponse.model_validate(item.product)
        product = ProductListItemResponse.model_validate(
            {
                **base_product.model_dump(),
                **summary,
            }
        )
        response.append(
            WatchlistItemResponse(
                id=item.id,
                canonical_product_id=item.canonical_product_id,
                created_at=item.created_at,
                product=product,
            )
        )

    return response


def get_user_watchlist(
    database_session: Session,
    *,
    user_id: int,
) -> WatchlistResponse:
    """Return the user's persistent product watchlist."""

    items = list_user_watchlist(database_session, user_id)
    serialized = _serialize_items(database_session, items)
    return WatchlistResponse(total=len(serialized), items=serialized)


def add_product_to_watchlist(
    database_session: Session,
    *,
    user_id: int,
    product_id: int,
) -> WatchlistItemResponse:
    """Save one active product, returning an existing item idempotently."""

    existing = get_user_watchlist_item(
        database_session,
        user_id=user_id,
        product_id=product_id,
    )
    if existing is not None:
        return _serialize_items(database_session, [existing])[0]

    product = get_active_product(database_session, product_id)
    if product is None:
        raise WatchlistProductNotFoundError("Product not found")

    item = create_watchlist_item(
        database_session,
        user_id=user_id,
        product=product,
    )
    try:
        database_session.commit()
        database_session.refresh(item)
    except IntegrityError:
        database_session.rollback()
        existing = get_user_watchlist_item(
            database_session,
            user_id=user_id,
            product_id=product_id,
        )
        if existing is None:
            raise
        return _serialize_items(database_session, [existing])[0]
    except Exception:
        database_session.rollback()
        raise

    item.product = product
    return _serialize_items(database_session, [item])[0]


def remove_product_from_watchlist(
    database_session: Session,
    *,
    user_id: int,
    product_id: int,
) -> None:
    """Remove one product from the authenticated user's watchlist."""

    item = get_user_watchlist_item(
        database_session,
        user_id=user_id,
        product_id=product_id,
    )
    if item is None:
        raise WatchlistItemNotFoundError("Watchlist item not found")

    try:
        delete_watchlist_item(database_session, item)
        database_session.commit()
    except Exception:
        database_session.rollback()
        raise
