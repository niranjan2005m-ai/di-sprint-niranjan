"""Central integer-only billing calculation and monthly history helpers for Gokula MilkFlow."""

import calendar
import re
from collections.abc import Iterable
from datetime import date, timedelta

from fastapi import HTTPException, status

from app.models import Delivery, Household, PausePeriod
from app.schemas import CalendarDayItem, DeliveryHistoryItem, MonthlyBillSummary
from app.services.status import derive_delivery_status, is_household_scheduled_for_date

MONTH_PATTERN = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")


def parse_year_month(month: str | None, reference_today: date) -> tuple[int, int]:
    """Parse YYYY-MM month query string or default to reference_today's month."""
    if not month:
        return reference_today.year, reference_today.month
    match = MONTH_PATTERN.match(month.strip())
    if not match:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="month must be in YYYY-MM format.",
        )
    return int(match.group(1)), int(match.group(2))


def calculate_delivery_amount_paise(quantity_ml: int, price_per_litre_paise: int) -> int:
    """Calculate delivery cost in whole paise using integer arithmetic only.

    Explicit rounding rule (half-up to nearest whole paise):
        amount_paise = (quantity_ml * price_per_litre_paise + 500) // 1000

    If the fractional remainder is >= 0.5 paise (remainder >= 500 out of 1000),
    the result rounds up by 1 paise; otherwise it rounds down.
    """
    if quantity_ml < 0:
        raise ValueError("quantity_ml must be non-negative.")
    if price_per_litre_paise < 0:
        raise ValueError("price_per_litre_paise must be non-negative.")

    return (quantity_ml * price_per_litre_paise + 500) // 1000


def calculate_billed_total_paise(deliveries: Iterable[Delivery]) -> int:
    """Sum dynamic amounts in integer paise for 'delivered' records only."""
    total_paise = 0
    for delivery in deliveries:
        if delivery.status == "delivered":
            total_paise += calculate_delivery_amount_paise(
                delivery.quantity_ml,
                delivery.price_per_litre_paise,
            )
    return total_paise


def build_monthly_bill_summary(
    household: Household,
    year: int,
    month: int,
    deliveries: Iterable[Delivery],
    pause_periods: Iterable[PausePeriod],
    reference_today: date,
) -> MonthlyBillSummary:
    """Compute a dynamic calendar-month bill summary for a household."""
    _, last_day = calendar.monthrange(year, month)
    month_start = date(year, month, 1)
    month_end = date(year, month, last_day)

    deliveries_by_date = {
        d.delivery_date: d
        for d in deliveries
        if month_start <= d.delivery_date <= month_end
    }
    pauses = list(pause_periods)

    delivered_days = 0
    not_delivered_days = 0
    paused_days = 0
    unmarked_days = 0
    total_delivered_ml = 0
    total_amount_paise = 0

    upper_date = min(month_end, reference_today)
    if upper_date >= month_start:
        num_days = (upper_date - month_start).days + 1
        for offset in range(num_days):
            day = month_start + timedelta(days=offset)
            delivery_row = deliveries_by_date.get(day)
            derived = derive_delivery_status(
                target_date=day,
                household=household,
                delivery_row=delivery_row,
                pause_periods=pauses,
                reference_today=reference_today,
            )
            if derived == "delivered" and delivery_row is not None:
                delivered_days += 1
                total_delivered_ml += delivery_row.quantity_ml
                total_amount_paise += calculate_delivery_amount_paise(
                    delivery_row.quantity_ml,
                    delivery_row.price_per_litre_paise,
                )
            elif derived == "not_delivered":
                not_delivered_days += 1
            elif derived == "paused":
                paused_days += 1
            elif derived == "unmarked":
                unmarked_days += 1

    return MonthlyBillSummary(
        year=year,
        month=month,
        delivered_days=delivered_days,
        not_delivered_days=not_delivered_days,
        paused_days=paused_days,
        unmarked_days=unmarked_days,
        total_delivered_ml=total_delivered_ml,
        total_amount_paise=total_amount_paise,
    )


def build_delivery_history_for_month(
    household: Household,
    year: int,
    month: int,
    deliveries_by_date: dict[date, Delivery],
    pauses: list[PausePeriod],
    reference_today: date,
) -> list[DeliveryHistoryItem]:
    """Build day-by-day history up to min(month_end, today) using strict 6 statuses."""
    _, last_day = calendar.monthrange(year, month)
    month_start = date(year, month, 1)
    month_end = date(year, month, last_day)
    history_end = min(month_end, reference_today)

    history: list[DeliveryHistoryItem] = []
    if history_end < month_start:
        return history

    total_days = (history_end - month_start).days + 1
    for offset in range(total_days - 1, -1, -1):
        day = month_start + timedelta(days=offset)
        delivery_row = deliveries_by_date.get(day)
        derived = derive_delivery_status(
            target_date=day,
            household=household,
            delivery_row=delivery_row,
            pause_periods=pauses,
            reference_today=reference_today,
        )
        if derived is None:
            continue

        if delivery_row is not None:
            amount_paise = (
                calculate_delivery_amount_paise(
                    delivery_row.quantity_ml,
                    delivery_row.price_per_litre_paise,
                )
                if delivery_row.status == "delivered"
                else 0
            )
            history.append(
                DeliveryHistoryItem(
                    delivery_date=day,
                    status=delivery_row.status,
                    delivery_id=delivery_row.id,
                    quantity_ml=delivery_row.quantity_ml,
                    price_per_litre_paise=delivery_row.price_per_litre_paise,
                    amount_paise=amount_paise,
                    not_delivered_reason=delivery_row.not_delivered_reason,
                )
            )
        else:
            history.append(
                DeliveryHistoryItem(
                    delivery_date=day,
                    status=derived,
                    delivery_id=None,
                    quantity_ml=household.daily_quantity_ml,
                    price_per_litre_paise=None,
                    amount_paise=0,
                    not_delivered_reason=None,
                )
            )

    return history


def build_calendar_days_for_month(
    household: Household,
    year: int,
    month: int,
    deliveries_by_date: dict[date, Delivery],
    pauses: list[PausePeriod],
    reference_today: date,
) -> list[CalendarDayItem]:
    """Build full calendar-month entries with strict 6 statuses plus is_scheduled."""
    _, last_day = calendar.monthrange(year, month)
    month_start = date(year, month, 1)

    days: list[CalendarDayItem] = []
    for offset in range(last_day):
        day = month_start + timedelta(days=offset)
        delivery_row = deliveries_by_date.get(day)
        derived = derive_delivery_status(
            target_date=day,
            household=household,
            delivery_row=delivery_row,
            pause_periods=pauses,
            reference_today=reference_today,
        )
        is_scheduled = (
            day > reference_today
            and derived is None
            and is_household_scheduled_for_date(household, day, pauses)
        )

        if delivery_row is not None:
            amount_paise = (
                calculate_delivery_amount_paise(
                    delivery_row.quantity_ml,
                    delivery_row.price_per_litre_paise,
                )
                if delivery_row.status == "delivered"
                else 0
            )
            days.append(
                CalendarDayItem(
                    delivery_date=day,
                    status=delivery_row.status,
                    is_scheduled=False,
                    delivery_id=delivery_row.id,
                    quantity_ml=delivery_row.quantity_ml,
                    price_per_litre_paise=delivery_row.price_per_litre_paise,
                    amount_paise=amount_paise,
                    not_delivered_reason=delivery_row.not_delivered_reason,
                )
            )
        else:
            days.append(
                CalendarDayItem(
                    delivery_date=day,
                    status=derived,
                    is_scheduled=is_scheduled,
                    delivery_id=None,
                    quantity_ml=household.daily_quantity_ml,
                    price_per_litre_paise=None,
                    amount_paise=0,
                    not_delivered_reason=None,
                )
            )

    return days
