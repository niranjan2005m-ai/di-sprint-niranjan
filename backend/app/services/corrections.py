"""Owner delivery resolution and immutable correction audit service."""

from datetime import date

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import MILK_PRICE_PER_LITRE_PAISE
from app.models import Delivery, DeliveryCorrection, Household, User


def apply_owner_correction(
    db: Session,
    owner_user: User,
    household: Household,
    delivery_date: date,
    corrected_status: str,
    correction_reason: str,
    not_delivered_reason: str | None,
    reference_today: date,
) -> tuple[Delivery, DeliveryCorrection]:
    """Resolve an unmarked past date or correct an existing delivery with audit history."""
    if delivery_date < household.start_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot record or correct a delivery before household start_date.",
        )

    if delivery_date > reference_today:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot record or correct future delivery dates.",
        )

    clean_not_delivered_reason = (not_delivered_reason or "").strip() or None
    if corrected_status == "not_delivered" and not clean_not_delivered_reason:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="not_delivered_reason is required when corrected_status is 'not_delivered'.",
        )

    clean_correction_reason = correction_reason.strip()
    if not clean_correction_reason:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="correction_reason is required.",
        )

    existing = db.scalar(
        select(Delivery).where(
            Delivery.household_id == household.id,
            Delivery.delivery_date == delivery_date,
        )
    )

    if existing is None:
        if delivery_date >= reference_today:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only past unmarked dates or existing delivery records can be corrected by the owner.",
            )
        if not household.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot create an unmarked delivery resolution for an inactive household without an existing record.",
            )

        delivery = Delivery(
            household_id=household.id,
            delivery_date=delivery_date,
            quantity_ml=household.daily_quantity_ml,
            price_per_litre_paise=MILK_PRICE_PER_LITRE_PAISE,
            status=corrected_status,
            marked_by=owner_user.id,
            not_delivered_reason=clean_not_delivered_reason if corrected_status == "not_delivered" else None,
        )
        db.add(delivery)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A delivery record for this household and date already exists.",
            )

        correction = DeliveryCorrection(
            delivery_id=delivery.id,
            original_status="unmarked",
            corrected_status=corrected_status,
            correction_reason=clean_correction_reason,
            owner_user_id=owner_user.id,
        )
        db.add(correction)
    else:
        original_status = existing.status
        new_reason = clean_not_delivered_reason if corrected_status == "not_delivered" else None
        if original_status == corrected_status and existing.not_delivered_reason == new_reason:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Corrected status and reason match the existing delivery record.",
            )

        existing.status = corrected_status
        existing.not_delivered_reason = new_reason
        delivery = existing

        correction = DeliveryCorrection(
            delivery_id=delivery.id,
            original_status=original_status,
            corrected_status=corrected_status,
            correction_reason=clean_correction_reason,
            owner_user_id=owner_user.id,
        )
        db.add(correction)

    db.commit()
    db.refresh(delivery)
    db.refresh(correction)
    return delivery, correction
