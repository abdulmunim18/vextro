from fastapi import APIRouter, Depends, HTTPException, Path, status
from sqlalchemy.orm import Session

from app.api.dependencies.roles import consumer_only
from app.core.database import get_db
from app.models.user import User
from app.schemas.watchlist import WatchlistItemResponse, WatchlistResponse
from app.services.watchlist_service import (
    WatchlistItemNotFoundError,
    WatchlistProductNotFoundError,
    add_product_to_watchlist,
    get_user_watchlist,
    remove_product_from_watchlist,
)


router = APIRouter(prefix="/api/v1/watchlist", tags=["watchlist"])


@router.get("", response_model=WatchlistResponse)
def list_watchlist_endpoint(
    current_user: User = Depends(consumer_only),
    database_session: Session = Depends(get_db),
) -> WatchlistResponse:
    """Return products saved by the authenticated consumer."""

    return get_user_watchlist(database_session, user_id=current_user.id)


@router.post(
    "/{product_id}",
    response_model=WatchlistItemResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_watchlist_item_endpoint(
    product_id: int = Path(..., ge=1),
    current_user: User = Depends(consumer_only),
    database_session: Session = Depends(get_db),
) -> WatchlistItemResponse:
    """Save one product to the authenticated consumer's watchlist."""

    try:
        return add_product_to_watchlist(
            database_session,
            user_id=current_user.id,
            product_id=product_id,
        )
    except WatchlistProductNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "WATCHLIST_PRODUCT_NOT_FOUND",
                "message": str(error),
            },
        ) from error


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_watchlist_item_endpoint(
    product_id: int = Path(..., ge=1),
    current_user: User = Depends(consumer_only),
    database_session: Session = Depends(get_db),
) -> None:
    """Remove one product from the authenticated consumer's watchlist."""

    try:
        remove_product_from_watchlist(
            database_session,
            user_id=current_user.id,
            product_id=product_id,
        )
    except WatchlistItemNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "WATCHLIST_ITEM_NOT_FOUND",
                "message": str(error),
            },
        ) from error
