"""Central integer-only billing calculation helpers for Gokula MilkFlow."""

from collections.abc import Iterable

from app.models import Delivery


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
