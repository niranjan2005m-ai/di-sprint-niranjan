"""Authentication router for phone + PIN login and current user lookup."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.models import Household, User
from app.schemas import LoginRequest, TokenResponse, UserOut
from app.services.auth import create_access_token
from app.services.security import verify_pin

router = APIRouter(prefix="/auth", tags=["auth"])


def _build_user_out(db: Session, user: User) -> UserOut:
    household_name: str | None = None
    if user.household_id is not None:
        household = db.get(Household, user.household_id)
        if household is not None:
            household_name = household.household_name

    return UserOut(
        id=user.id,
        name=user.name,
        phone=user.phone,
        role=user.role,
        household_id=user.household_id,
        household_name=household_name,
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Authenticate a user by phone and PIN and return a signed JWT access token."""
    user = db.scalar(select(User).where(User.phone == payload.phone))
    if user is None or not verify_pin(payload.pin, user.pin_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid phone identifier or PIN.",
        )

    access_token = create_access_token(user.id)
    return TokenResponse(
        access_token=access_token,
        user=_build_user_out(db, user),
    )


@router.get("/me", response_model=UserOut)
def get_me(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserOut:
    """Return the authenticated user's current database profile."""
    return _build_user_out(db, current_user)
