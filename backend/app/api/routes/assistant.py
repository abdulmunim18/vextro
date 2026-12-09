"""Authenticated routes for the grounded shopping assistant."""

import threading
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies.roles import consumer_or_admin
from app.core.config import settings
from app.core.database import get_db
from app.models.user import User
from app.schemas.assistant import (
    AssistantMessageCreate,
    AssistantTurnResponse,
    ConversationCreate,
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationResponse,
)
from app.services.assistant_service import AssistantService


router = APIRouter(
    prefix="/api/v1/assistant",
    tags=["shopping-assistant"],
)
assistant_service = AssistantService()


class PerUserRateLimit:
    """At most ``limit`` messages per user in any 60-second window.

    Each message can call two paid model providers. The window lives in
    this process, so with several API workers each worker counts on its own.
    """

    def __init__(self) -> None:
        self._sent: dict[int, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, user_id: int, limit: int) -> None:
        if limit <= 0:
            return
        now = time.monotonic()
        with self._lock:
            sent = self._sent[user_id]
            while sent and now - sent[0] >= 60:
                sent.popleft()
            if len(sent) >= limit:
                retry_after = max(int(60 - (now - sent[0])) + 1, 1)
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=(
                        "Too many assistant messages. Please wait a moment "
                        "and try again."
                    ),
                    headers={"Retry-After": str(retry_after)},
                )
            sent.append(now)


assistant_rate_limit = PerUserRateLimit()


@router.post(
    "/conversations",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_conversation_endpoint(
    payload: ConversationCreate,
    current_user: User = Depends(consumer_or_admin),
    database_session: Session = Depends(get_db),
) -> ConversationResponse:
    """Create a private multi-turn conversation."""

    return assistant_service.create_conversation(
        database_session,
        user_id=current_user.id,
        payload=payload,
    )


@router.get(
    "/conversations",
    response_model=ConversationListResponse,
)
def list_conversations_endpoint(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(consumer_or_admin),
    database_session: Session = Depends(get_db),
) -> ConversationListResponse:
    """List the authenticated user's conversations."""

    return assistant_service.list_conversations(
        database_session,
        user_id=current_user.id,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetailResponse,
)
def read_conversation_endpoint(
    conversation_id: int = Path(ge=1),
    message_limit: int = Query(default=100, ge=1, le=200),
    before_message_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(consumer_or_admin),
    database_session: Session = Depends(get_db),
) -> ConversationDetailResponse:
    """Return one private conversation and its messages."""

    return assistant_service.get_conversation(
        database_session,
        conversation_id=conversation_id,
        user_id=current_user.id,
        message_limit=message_limit,
        before_message_id=before_message_id,
    )


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=AssistantTurnResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_assistant_message_endpoint(
    payload: AssistantMessageCreate,
    conversation_id: int = Path(ge=1),
    current_user: User = Depends(consumer_or_admin),
    database_session: Session = Depends(get_db),
) -> AssistantTurnResponse:
    """Persist a user message and return a grounded response."""

    assistant_rate_limit.check(
        current_user.id,
        settings.assistant_rate_limit_per_minute,
    )
    return assistant_service.add_user_message(
        database_session,
        conversation_id=conversation_id,
        user_id=current_user.id,
        payload=payload,
    )
