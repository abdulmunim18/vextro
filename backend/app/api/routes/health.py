from fastapi import APIRouter, HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.core.database import engine


router = APIRouter(tags=["Health"])


@router.get("/health")
def application_health() -> dict[str, str]:
    """Check whether the FastAPI application is running."""

    return {
        "status": "healthy",
        "project": settings.app_name,
        "version": settings.app_version,
    }


@router.get("/database/health")
def database_health() -> dict[str, str]:
    """Check whether the application can connect to PostgreSQL."""

    # This route is public, so it says only whether the database answers:
    # the database name, login role and server version stay private.
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))

        return {"status": "healthy"}

    except SQLAlchemyError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connection is unavailable.",
        ) from error