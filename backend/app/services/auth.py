"""JWT token generation and verification helpers."""

import uuid
from datetime import datetime, timedelta, timezone

import jwt

from app.config import get_settings, validate_jwt_secret


def create_access_token(user_id: uuid.UUID, expires_hours: int | None = None) -> str:
    """Create a signed JWT access token containing only subject and timestamps."""
    settings = get_settings()
    secret = validate_jwt_secret(settings.jwt_secret_key)
    hours = settings.jwt_expire_hours if expires_hours is None else expires_hours
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=hours)).timestamp()),
    }
    return jwt.encode(payload, secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> uuid.UUID:
    """Validate a JWT signature and expiration and return the subject user UUID."""
    settings = get_settings()
    secret = validate_jwt_secret(settings.jwt_secret_key)
    payload = jwt.decode(
        token,
        secret,
        algorithms=[settings.jwt_algorithm],
        options={"require": ["sub", "exp"]},
    )
    return uuid.UUID(str(payload["sub"]))
