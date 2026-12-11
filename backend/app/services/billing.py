"""Central integer-only billing calculation helpers for Gokula MilkFlow."""

import calendar
from collections.abc import Iterable
from datetime import date, timedelta

from app.models import Delivery, Household, PausePeriod
from app.schemas import MonthlyBillSummary
from app.services.status import derive_delivery_status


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
