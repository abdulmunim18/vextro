"""Record and erase a consumer's shopping actions (module 6.6)."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.canonical_product import CanonicalProduct
from app.models.user_event import UserEvent

# Reloading a page or typing the same search again is one action, not many.
REPEAT_WINDOW = timedelta(minutes=30)


class ProductNotFoundError(LookupError):
    """The event names a product that is not in the active catalog."""


def record_event(
    database_session: Session,
    *,
    user_id: int,
    event_type: str,
    product_id: int | None,
    search_query: str | None,
    now: datetime | None = None,
) -> bool:
    """Store the action unless it repeats one from the last half hour."""

    if product_id is not None:
        found = database_session.scalar(
            select(CanonicalProduct.id).where(
                CanonicalProduct.id == product_id,
                CanonicalProduct.is_active.is_(True),
            )
        )
        if found is None:
            raise ProductNotFoundError("Product not found.")
    cutoff = (now or datetime.now(timezone.utc)) - REPEAT_WINDOW
    repeated = database_session.scalar(
        select(UserEvent.id)
        .where(
            UserEvent.user_id == user_id,
            UserEvent.event_type == event_type,
            UserEvent.canonical_product_id.is_(None)
            if product_id is None
            else UserEvent.canonical_product_id == product_id,
            UserEvent.search_query.is_(None) if search_query is None else UserEvent.search_query == search_query,
            UserEvent.created_at >= cutoff,
        )
        .limit(1)
    )
    if repeated is not None:
        return False
    database_session.add(
        UserEvent(
            user_id=user_id,
            event_type=event_type,
            canonical_product_id=product_id,
            search_query=search_query,
        )
    )
    database_session.commit()
    return True


def erase_events(database_session: Session, *, user_id: int) -> int:
    """Delete this account's recorded actions."""

    result = database_session.execute(delete(UserEvent).where(UserEvent.user_id == user_id))
    database_session.commit()
    return int(result.rowcount or 0)
