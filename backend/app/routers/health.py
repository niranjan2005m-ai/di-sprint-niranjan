"""Health check router verifying backend and PostgreSQL connectivity."""

from collections.abc import Generator

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_session_factory
from app.schemas import HealthResponse

router = APIRouter(tags=["health"])


def get_optional_db() -> Generator[Session | None, None, None]:
    """Yield a database session or None if DATABASE_URL is not configured."""
    try:
        session_factory = get_session_factory()
    except RuntimeError:
        yield None
        return

    db = session_factory()
    try:
        yield db
    finally:
        db.close()


@router.get("/health", response_model=HealthResponse)
def health_check(db: Session | None = Depends(get_optional_db)) -> HealthResponse | JSONResponse:
    """Check backend availability and perform a real SELECT 1 database check."""
    if db is None:
        payload = HealthResponse(
            status="degraded",
            backend="connected",
            database="unavailable",
            detail="Database connection is not configured.",
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(),
        )

    try:
        db.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError):
        payload = HealthResponse(
            status="degraded",
            backend="connected",
            database="unavailable",
            detail="Database connectivity check failed.",
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(),
        )

    return HealthResponse(
        status="ok",
        backend="connected",
        database="connected",
    )
