"""Authoritative delivery status derivation and Asia/Kolkata date helpers."""

from collections.abc import Iterable
from datetime import date, datetime

from app.config import BUSINESS_TIMEZONE
from app.models import Delivery, Household, PausePeriod


def now_ist() -> datetime:
    """Return the current timezone-aware datetime in Asia/Kolkata."""
    return datetime.now(BUSINESS_TIMEZONE)


def as_ist(value: datetime) -> datetime:
    """Normalize an aware clock before deriving business dates; never assume a naive zone."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Business time must be timezone-aware.")
    return value.astimezone(BUSINESS_TIMEZONE)


def today_ist() -> date:
    """Return the current business date in Asia/Kolkata."""
    return now_ist().date()


def is_date_paused(target_date: date, pause_periods: Iterable[PausePeriod]) -> bool:
    """Return True if target_date falls inside an inclusive active non-cancelled pause."""
    for pause in pause_periods:
        if pause.cancelled_at is not None:
            continue
        if pause.start_date <= target_date and (pause.end_date is None or target_date <= pause.end_date):
            return True
    return False


def is_household_scheduled_for_date(
    household: Household,
    target_date: date,
    pause_periods: Iterable[PausePeriod],
) -> bool:
    """Return True if household should receive milk on target_date."""
    return (
        household.is_active
        and target_date >= household.start_date
        and not is_date_paused(target_date, pause_periods)
    )


def derive_delivery_status(
    target_date: date,
    household: Household,
    delivery_row: Delivery | None,
    pause_periods: Iterable[PausePeriod],
    reference_today: date,
) -> str | None:
    """Derive delivery status strictly per PROJECT.md rules.

    Returns one of: 'delivered', 'not_delivered', 'not_subscribed', 'paused',
    'pending', 'unmarked', or None when a future/inactive date has no stored row.
    """
    if delivery_row is not None:
        return delivery_row.status

    if target_date < household.start_date:
        return "not_subscribed"

    if is_date_paused(target_date, pause_periods):
        return "paused"

    if not household.is_active:
        return None

    if target_date > reference_today:
        return None

    if target_date == reference_today:
        return "pending"

    return "unmarked"
