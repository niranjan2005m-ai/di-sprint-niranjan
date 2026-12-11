"""Delivery staff API routes restricted strictly to today's active delivery route."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import MILK_PRICE_PER_LITRE_PAISE
from app.database import get_db
from app.dependencies import require_roles
from app.models import Delivery, Household, PausePeriod, User
from app.schemas import (
    DeliveryOut,
    StaffDashboardResponse,
    StaffDeliveryItem,
    StaffMarkDeliveryRequest,
    StaffPausedHouseholdItem,
)
from app.services.billing import calculate_delivery_amount_paise
from app.services.status import is_date_paused, is_household_scheduled_for_date, today_ist

router = APIRouter(
    prefix="/staff",
    tags=["staff"],
    dependencies=[Depends(require_roles("staff"))],
)


@router.get("/deliveries", response_model=StaffDashboardResponse)
def get_today_staff_deliveries(db: Session = Depends(get_db)) -> StaffDashboardResponse:
    """Return today's active, subscribed, non-paused households for delivery staff."""
    today = today_ist()
    households = list(db.scalars(select(Household).order_by(Household.household_name.asc())))
    pauses = list(db.scalars(select(PausePeriod).where(PausePeriod.cancelled_at.is_(None))))
    today_deliveries = list(db.scalars(select(Delivery).where(Delivery.delivery_date == today)))

    pauses_by_household: dict = {}
    for pause in pauses:
        pauses_by_household.setdefault(pause.household_id, []).append(pause)

    deliveries_by_household = {d.household_id: d for d in today_deliveries}

    items: list[StaffDeliveryItem] = []
    paused_households: list[StaffPausedHouseholdItem] = []
    pending_count = 0
    delivered_count = 0
    not_delivered_count = 0

    for household in households:
        hh_pauses = pauses_by_household.get(household.id, [])
        if household.is_active and today >= household.start_date and is_date_paused(today, hh_pauses):
            matching_pause = next(
                (
                    p
                    for p in hh_pauses
                    if p.cancelled_at is None
                    and p.start_date <= today
                    and (p.end_date is None or today <= p.end_date)
                ),
                None,
            )
            if matching_pause is not None:
                paused_households.append(
                    StaffPausedHouseholdItem(
                        household_id=household.id,
                        household_name=household.household_name,
                        address=household.address,
                        landmark=household.landmark,
                        daily_quantity_ml=household.daily_quantity_ml,
                        pause_start_date=matching_pause.start_date,
                        pause_end_date=matching_pause.end_date,
                    )
                )
            continue

        if not is_household_scheduled_for_date(household, today, hh_pauses):
            continue

        delivery = deliveries_by_household.get(household.id)
        if delivery is None:
            item_status = "pending"
            pending_count += 1
        elif delivery.status == "delivered":
            item_status = "delivered"
            delivered_count += 1
        else:
            item_status = "not_delivered"
            not_delivered_count += 1

        items.append(
            StaffDeliveryItem(
                household_id=household.id,
                household_name=household.household_name,
                address=household.address,
                landmark=household.landmark,
                daily_quantity_ml=household.daily_quantity_ml,
                status=item_status,
                delivery_id=delivery.id if delivery else None,
                not_delivered_reason=delivery.not_delivered_reason if delivery else None,
                marked_at=delivery.updated_at if delivery else None,
            )
        )

    return StaffDashboardResponse(
        delivery_date=today,
        total_count=len(items),
        pending_count=pending_count,
        delivered_count=delivered_count,
        not_delivered_count=not_delivered_count,
        items=items,
        paused_households=paused_households,
    )


@router.post("/deliveries", response_model=DeliveryOut, status_code=status.HTTP_201_CREATED)
def mark_today_delivery(
    payload: StaffMarkDeliveryRequest,
    current_user: User = Depends(require_roles("staff")),
    db: Session = Depends(get_db),
) -> DeliveryOut:
    """Mark today's delivery for an active, subscribed, non-paused household."""
    today = today_ist()
    household = db.get(Household, payload.household_id)
    if household is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Household not found.",
        )

    if not household.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot mark delivery for an inactive household.",
        )

    if today < household.start_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Household subscription has not started yet.",
        )

    hh_pauses = list(
        db.scalars(
            select(PausePeriod).where(
                PausePeriod.household_id == household.id,
                PausePeriod.cancelled_at.is_(None),
            )
        )
    )
    if is_date_paused(today, hh_pauses):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Household is paused today and excluded from delivery.",
        )

    reason = (payload.not_delivered_reason or "").strip() or None
    if payload.status == "not_delivered" and not reason:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A non-empty reason is required when marking a delivery as not_delivered.",
        )

    existing = db.scalar(
        select(Delivery).where(
            Delivery.household_id == household.id,
            Delivery.delivery_date == today,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Today's delivery for this household has already been marked.",
        )

    delivery = Delivery(
        household_id=household.id,
        delivery_date=today,
        quantity_ml=household.daily_quantity_ml,
        price_per_litre_paise=MILK_PRICE_PER_LITRE_PAISE,
        status=payload.status,
        marked_by=current_user.id,
        not_delivered_reason=reason if payload.status == "not_delivered" else None,
    )
    db.add(delivery)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Today's delivery for this household has already been marked.",
        )

    db.refresh(delivery)
    amount_paise = (
        calculate_delivery_amount_paise(delivery.quantity_ml, delivery.price_per_litre_paise)
        if delivery.status == "delivered"
        else 0
    )
    return DeliveryOut(
        id=delivery.id,
        household_id=delivery.household_id,
        delivery_date=delivery.delivery_date,
        quantity_ml=delivery.quantity_ml,
        price_per_litre_paise=delivery.price_per_litre_paise,
        amount_paise=amount_paise,
        status=delivery.status,
        marked_by=delivery.marked_by,
        not_delivered_reason=delivery.not_delivered_reason,
        created_at=delivery.created_at,
        updated_at=delivery.updated_at,
    )
