"""Pause and resume business rules with 9 PM Asia/Kolkata cutoff enforcement."""

import uuid
from datetime import date, datetime, time, timedelta

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import BUSINESS_TIMEZONE
from app.models import Household, PausePeriod, User, utc_now
from app.services.status import as_ist, now_ist

CUTOFF_TIME = time(21, 0)


def cutoff_for_date(target_date: date) -> datetime:
    """Return the inclusive 9 PM IST deadline on the previous business day."""
    return datetime.combine(target_date - timedelta(days=1), CUTOFF_TIME, tzinfo=BUSINESS_TIMEZONE)


def validate_cutoff_for_date(target_date: date, current_ist: datetime) -> None:
    """Allow submission at exactly 21:00:00 IST; reject any instant after it."""
    current_ist = as_ist(current_ist)
    today = current_ist.date()
    if target_date < today:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot schedule or modify pauses for past dates.",
        )

    cutoff_dt = cutoff_for_date(target_date)
    if current_ist > cutoff_dt:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Cutoff passed for {target_date.isoformat()}. "
                "Changes must be submitted by 9:00 PM Asia/Kolkata on the previous day."
                f" Deadline: {cutoff_dt:%Y-%m-%d %H:%M:%S} IST; "
                f"checked at {current_ist.replace(tzinfo=None).isoformat(sep=' ')} IST."
            ),
        )


def pauses_overlap(
    start_a: date,
    end_a: date | None,
    start_b: date,
    end_b: date | None,
) -> bool:
    """Return True if two inclusive pause ranges (with None representing open-ended) overlap."""
    a_before_b_end = end_b is None or start_a <= end_b
    b_before_a_end = end_a is None or start_b <= end_a
    return a_before_b_end and b_before_a_end


def create_pause_period(
    db: Session,
    household: Household,
    actor: User,
    start_date: date,
    end_date: date | None,
    current_ist: datetime | None = None,
    message_id: uuid.UUID | None = None,
    commit: bool = True,
) -> PausePeriod:
    """Create a validated non-overlapping pause period for an active household."""
    if not household.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Inactive households cannot schedule new pauses.",
        )

    if end_date is not None and end_date < start_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pause end_date cannot be earlier than start_date.",
        )

    if start_date < household.start_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pause start_date cannot be before household subscription start_date.",
        )

    reference_now = current_ist or now_ist()
    validate_cutoff_for_date(start_date, reference_now)

    active_pauses = list(
        db.scalars(
            select(PausePeriod).where(
                PausePeriod.household_id == household.id,
                PausePeriod.cancelled_at.is_(None),
            )
        )
    )
    for existing in active_pauses:
        if pauses_overlap(start_date, end_date, existing.start_date, existing.end_date):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This pause overlaps with an existing active pause period.",
            )

    pause = PausePeriod(
        household_id=household.id,
        start_date=start_date,
        end_date=end_date,
        created_by=actor.id,
        message_id=message_id,
    )
    db.add(pause)
    if commit:
        db.commit()
        db.refresh(pause)
    else:
        db.flush()
    return pause


def resume_pause_period(
    db: Session,
    pause: PausePeriod,
    resume_date: date,
    current_ist: datetime | None = None,
    commit: bool = True,
) -> PausePeriod:
    """Resume deliveries on resume_date per PROJECT.md without extending the pause."""
    if pause.cancelled_at is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This pause has already been cancelled.",
        )

    reference_now = current_ist or now_ist()
    validate_cutoff_for_date(resume_date, reference_now)

    if resume_date <= pause.start_date:
        pause.cancelled_at = utc_now()
    elif pause.end_date is None or resume_date <= pause.end_date:
        pause.end_date = resume_date - timedelta(days=1)
    # If resume_date > pause.end_date, leave pause unchanged and never extend it.

    if commit:
        db.commit()
        db.refresh(pause)
    else:
        db.flush()
    return pause
