"""Pydantic schemas for Gokula MilkFlow API responses."""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Response payload for GET /health."""

    status: str
    backend: str
    database: str
    detail: str | None = None
