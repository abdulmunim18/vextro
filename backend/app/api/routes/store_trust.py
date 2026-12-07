"""Public Store Trust Index: a VEXTRO estimate per store."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.store_trust import StoreTrustListResponse
from app.services.store_trust_service import StoreTrustService

router = APIRouter(prefix="/api/v1/stores", tags=["store-trust"])
service = StoreTrustService()


@router.get("/trust", response_model=StoreTrustListResponse)
def list_store_trust(session: Session = Depends(get_db)) -> StoreTrustListResponse:
    """Every active store's index, computed from current stored evidence."""
    return service.stores(session)
