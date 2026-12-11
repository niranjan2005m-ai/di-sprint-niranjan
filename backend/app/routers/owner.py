"""Dairy owner API routes for oversight, billing, corrections, and messages."""

import uuid
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_roles
from app.models import Delivery, DeliveryCorrection, Household, Message, PausePeriod, User
from app.schemas import (
    AiPauseConfirmResponse,
    AiPausePreviewResponse,
    DeliveryCorrectionOut,
    DeliveryOut,
    HouseholdSummaryOut,
    MessageOut,
    MessageStatusUpdateRequest,
    OwnerCorrectionRequest,
    OwnerCorrectionResponse,
    OwnerDashboardResponse,
    OwnerDeliveryProofItem,
    OwnerHouseholdBillItem,
    OwnerHouseholdDetailResponse,
    OwnerUnmarkedItem,
    OwnerWhatsappConfirmRequest,
    OwnerWhatsappPreviewRequest,
    PauseOut,
    TomorrowRequirementHousehold,
)
from app.services.ai_pause import confirm_ai_pause_request, preview_ai_pause_request
from app.services.billing import (
    build_delivery_history_for_month,
    build_monthly_bill_summary,
    calculate_delivery_amount_paise,
    parse_year_month,
)
from app.services.corrections import apply_owner_correction
from app.services.status import (
    derive_delivery_status,
    is_household_scheduled_for_date,
    today_ist,
)

router = APIRouter(
    prefix="/owner",
    tags=["owner"],
    dependencies=[Depends(require_roles("owner"))],
)


def _find_unmarked_items(
    households: list[Household],
    deliveries: list[Delivery],
    pauses: list[PausePeriod],
    reference_today: date,
) -> list[OwnerUnmarkedItem]:
    """Identify past dates where an active subscribed non-paused household lacks a delivery."""
    if not households:
        return []

    yesterday = reference_today - timedelta(days=1)
    delivery_keys = {(d.household_id, d.delivery_date) for d in deliveries}
    pauses_by_hh: dict[uuid.UUID, list[PausePeriod]] = {}
    for pause in pauses:
        pauses_by_hh.setdefault(pause.household_id, []).append(pause)

    items: list[OwnerUnmarkedItem] = []
    for household in households:
        if not household.is_active or household.start_date > yesterday:
            continue
        hh_pauses = pauses_by_hh.get(household.id, [])
        num_days = (yesterday - household.start_date).days + 1
        for offset in range(num_days):
            day = household.start_date + timedelta(days=offset)
            if (household.id, day) in delivery_keys:
                continue
            derived = derive_delivery_status(
                target_date=day,
                household=household,
                delivery_row=None,
                pause_periods=hh_pauses,
                reference_today=reference_today,
            )
            if derived == "unmarked":
                items.append(
                    OwnerUnmarkedItem(
                        household_id=household.id,
                        household_name=household.household_name,
                        address=household.address,
                        delivery_date=day,
                        daily_quantity_ml=household.daily_quantity_ml,
                    )
                )

    items.sort(key=lambda item: (item.delivery_date, item.household_name), reverse=True)
    return items


@router.get("/dashboard", response_model=OwnerDashboardResponse)
def get_owner_dashboard(
    month: str | None = Query(default=None, description="Calendar month in YYYY-MM format"),
    db: Session = Depends(get_db),
) -> OwnerDashboardResponse:
    """Return owner summary including tomorrow's milk requirement and monthly billing total."""
    today = today_ist()
    tomorrow = today + timedelta(days=1)
    year, month_num = parse_year_month(month, today)

    households = list(db.scalars(select(Household).order_by(Household.household_name.asc())))
    pauses = list(db.scalars(select(PausePeriod).where(PausePeriod.cancelled_at.is_(None))))
    deliveries = list(db.scalars(select(Delivery)))

    pauses_by_hh: dict[uuid.UUID, list[PausePeriod]] = {}
    for pause in pauses:
        pauses_by_hh.setdefault(pause.household_id, []).append(pause)

    deliveries_by_hh: dict[uuid.UUID, list[Delivery]] = {}
    for delivery in deliveries:
        deliveries_by_hh.setdefault(delivery.household_id, []).append(delivery)

    today_deliveries_by_hh = {d.household_id: d for d in deliveries if d.delivery_date == today}

    tomorrow_households: list[TomorrowRequirementHousehold] = []
    tomorrow_total_ml = 0
    active_household_count = 0
    total_monthly_bill_paise = 0
    today_total_active_route = 0
    today_delivered_count = 0
    today_not_delivered_count = 0
    today_pending_count = 0

    for household in households:
        if household.is_active:
            active_household_count += 1

        hh_pauses = pauses_by_hh.get(household.id, [])
        hh_bill = build_monthly_bill_summary(
            household=household,
            year=year,
            month=month_num,
            deliveries=deliveries_by_hh.get(household.id, []),
            pause_periods=hh_pauses,
            reference_today=today,
        )
        total_monthly_bill_paise += hh_bill.total_amount_paise

        if is_household_scheduled_for_date(household, tomorrow, hh_pauses):
            tomorrow_total_ml += household.daily_quantity_ml
            tomorrow_households.append(
                TomorrowRequirementHousehold(
                    household_id=household.id,
                    household_name=household.household_name,
                    daily_quantity_ml=household.daily_quantity_ml,
                )
            )

        if is_household_scheduled_for_date(household, today, hh_pauses):
            today_total_active_route += 1
            today_delivery = today_deliveries_by_hh.get(household.id)
            if today_delivery is None:
                today_pending_count += 1
            elif today_delivery.status == "delivered":
                today_delivered_count += 1
            else:
                today_not_delivered_count += 1

    unmarked_items = _find_unmarked_items(households, deliveries, pauses, today)
    open_messages_count = db.scalar(
        select(func.count(Message.id)).where(Message.status.in_(["open", "under_review"]))
    ) or 0

    return OwnerDashboardResponse(
        today_ist=today,
        tomorrow_ist=tomorrow,
        active_household_count=active_household_count,
        total_monthly_bill_paise=total_monthly_bill_paise,
        tomorrow_total_ml=tomorrow_total_ml,
        tomorrow_household_count=len(tomorrow_households),
        tomorrow_households=tomorrow_households,
        today_total_active_route=today_total_active_route,
        today_delivered_count=today_delivered_count,
        today_not_delivered_count=today_not_delivered_count,
        today_pending_count=today_pending_count,
        unmarked_past_count=len(unmarked_items),
        open_messages_count=open_messages_count,
    )


@router.get("/households", response_model=list[OwnerHouseholdBillItem])
def get_owner_households_and_bills(
    month: str | None = Query(default=None, description="Calendar month in YYYY-MM format"),
    db: Session = Depends(get_db),
) -> list[OwnerHouseholdBillItem]:
    """Return all households (including inactive with history) and dynamic monthly bills."""
    today = today_ist()
    if month:
        parts = month.strip().split("-")
        if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
            raise HTTPException(status_code=400, detail="month must be in YYYY-MM format.")
        year, month_num = int(parts[0]), int(parts[1])
        if not (1 <= month_num <= 12):
            raise HTTPException(status_code=400, detail="Invalid calendar month.")
    else:
        year, month_num = today.year, today.month

    households = list(db.scalars(select(Household).order_by(Household.household_name.asc())))
    deliveries = list(db.scalars(select(Delivery)))
    pauses = list(db.scalars(select(PausePeriod).where(PausePeriod.cancelled_at.is_(None))))

    deliveries_by_hh: dict[uuid.UUID, list[Delivery]] = {}
    for delivery in deliveries:
        deliveries_by_hh.setdefault(delivery.household_id, []).append(delivery)

    pauses_by_hh: dict[uuid.UUID, list[PausePeriod]] = {}
    for pause in pauses:
        pauses_by_hh.setdefault(pause.household_id, []).append(pause)

    results: list[OwnerHouseholdBillItem] = []
    for household in households:
        bill = build_monthly_bill_summary(
            household=household,
            year=year,
            month=month_num,
            deliveries=deliveries_by_hh.get(household.id, []),
            pause_periods=pauses_by_hh.get(household.id, []),
            reference_today=today,
        )
        results.append(
            OwnerHouseholdBillItem(
                household=HouseholdSummaryOut(
                    id=household.id,
                    household_name=household.household_name,
                    address=household.address,
                    landmark=household.landmark,
                    daily_quantity_ml=household.daily_quantity_ml,
                    start_date=household.start_date,
                    is_active=household.is_active,
                ),
                monthly_bill=bill,
            )
        )
    return results


@router.get("/households/{household_id}", response_model=OwnerHouseholdDetailResponse)
def get_owner_household_detail(
    household_id: uuid.UUID,
    month: str | None = Query(default=None, description="Calendar month in YYYY-MM format"),
    db: Session = Depends(get_db),
) -> OwnerHouseholdDetailResponse:
    """Return a single household's profile, monthly bill breakdown, pauses, and history."""
    household = db.get(Household, household_id)
    if household is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Household not found.",
        )

    today = today_ist()
    year, month_num = parse_year_month(month, today)

    deliveries = list(
        db.scalars(
            select(Delivery)
            .where(Delivery.household_id == household.id)
            .order_by(Delivery.delivery_date.desc())
        )
    )
    deliveries_by_date = {d.delivery_date: d for d in deliveries}

    pauses = list(
        db.scalars(
            select(PausePeriod)
            .where(PausePeriod.household_id == household.id)
            .order_by(PausePeriod.start_date.desc(), PausePeriod.created_at.desc())
        )
    )

    monthly_bill = build_monthly_bill_summary(
        household=household,
        year=year,
        month=month_num,
        deliveries=deliveries,
        pause_periods=pauses,
        reference_today=today,
    )
    history = build_delivery_history_for_month(
        household=household,
        year=year,
        month=month_num,
        deliveries_by_date=deliveries_by_date,
        pauses=pauses,
        reference_today=today,
    )

    return OwnerHouseholdDetailResponse(
        today_ist=today,
        household=HouseholdSummaryOut(
            id=household.id,
            household_name=household.household_name,
            address=household.address,
            landmark=household.landmark,
            daily_quantity_ml=household.daily_quantity_ml,
            start_date=household.start_date,
            is_active=household.is_active,
        ),
        monthly_bill=monthly_bill,
        pauses=[
            PauseOut(
                id=p.id,
                household_id=p.household_id,
                start_date=p.start_date,
                end_date=p.end_date,
                created_at=p.created_at,
                cancelled_at=p.cancelled_at,
                is_active=p.cancelled_at is None,
            )
            for p in pauses
        ],
        history=history,
    )


@router.get("/deliveries", response_model=list[OwnerDeliveryProofItem])
def get_owner_daily_delivery_proof(
    delivery_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[OwnerDeliveryProofItem]:
    """Return daily delivery proof across all households for a selected date."""
    today = today_ist()
    target_date = delivery_date or today

    households = list(db.scalars(select(Household).order_by(Household.household_name.asc())))
    pauses = list(db.scalars(select(PausePeriod).where(PausePeriod.cancelled_at.is_(None))))
    day_deliveries = list(
        db.scalars(select(Delivery).where(Delivery.delivery_date == target_date))
    )
    users_by_id = {u.id: u for u in db.scalars(select(User))}

    pauses_by_hh: dict[uuid.UUID, list[PausePeriod]] = {}
    for pause in pauses:
        pauses_by_hh.setdefault(pause.household_id, []).append(pause)

    deliveries_by_hh = {d.household_id: d for d in day_deliveries}

    correction_counts: dict[uuid.UUID, int] = {}
    if day_deliveries:
        delivery_ids = [d.id for d in day_deliveries]
        for delivery_id, count in db.execute(
            select(DeliveryCorrection.delivery_id, func.count(DeliveryCorrection.id))
            .where(DeliveryCorrection.delivery_id.in_(delivery_ids))
            .group_by(DeliveryCorrection.delivery_id)
        ):
            correction_counts[delivery_id] = count

    items: list[OwnerDeliveryProofItem] = []
    for household in households:
        delivery = deliveries_by_hh.get(household.id)
        derived = derive_delivery_status(
            target_date=target_date,
            household=household,
            delivery_row=delivery,
            pause_periods=pauses_by_hh.get(household.id, []),
            reference_today=today,
        )
        if derived is None:
            continue

        if delivery is not None:
            marker = users_by_id.get(delivery.marked_by)
            amount_paise = (
                calculate_delivery_amount_paise(
                    delivery.quantity_ml,
                    delivery.price_per_litre_paise,
                )
                if delivery.status == "delivered"
                else 0
            )
            items.append(
                OwnerDeliveryProofItem(
                    household_id=household.id,
                    household_name=household.household_name,
                    address=household.address,
                    delivery_date=target_date,
                    status=delivery.status,
                    delivery_id=delivery.id,
                    quantity_ml=delivery.quantity_ml,
                    amount_paise=amount_paise,
                    marked_by_name=marker.name if marker else None,
                    not_delivered_reason=delivery.not_delivered_reason,
                    updated_at=delivery.updated_at,
                    correction_count=correction_counts.get(delivery.id, 0),
                )
            )
        else:
            items.append(
                OwnerDeliveryProofItem(
                    household_id=household.id,
                    household_name=household.household_name,
                    address=household.address,
                    delivery_date=target_date,
                    status=derived,
                    delivery_id=None,
                    quantity_ml=household.daily_quantity_ml,
                    amount_paise=0,
                    marked_by_name=None,
                    not_delivered_reason=None,
                    updated_at=None,
                    correction_count=0,
                )
            )

    return items


@router.get("/unmarked", response_model=list[OwnerUnmarkedItem])
def get_owner_unmarked_deliveries(db: Session = Depends(get_db)) -> list[OwnerUnmarkedItem]:
    """Identify all past unmarked deliveries for active, subscribed, non-paused households."""
    today = today_ist()
    households = list(db.scalars(select(Household).order_by(Household.household_name.asc())))
    deliveries = list(db.scalars(select(Delivery)))
    pauses = list(db.scalars(select(PausePeriod).where(PausePeriod.cancelled_at.is_(None))))
    return _find_unmarked_items(households, deliveries, pauses, today)


@router.post("/deliveries/correct", response_model=OwnerCorrectionResponse)
def correct_or_resolve_delivery(
    payload: OwnerCorrectionRequest,
    current_user: User = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
) -> OwnerCorrectionResponse:
    """Resolve a past unmarked delivery or correct an existing delivery with audit history."""
    household = db.get(Household, payload.household_id)
    if household is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Household not found.",
        )

    delivery, correction = apply_owner_correction(
        db=db,
        owner_user=current_user,
        household=household,
        delivery_date=payload.delivery_date,
        corrected_status=payload.corrected_status,
        correction_reason=payload.correction_reason,
        not_delivered_reason=payload.not_delivered_reason,
        reference_today=today_ist(),
    )
    amount_paise = (
        calculate_delivery_amount_paise(delivery.quantity_ml, delivery.price_per_litre_paise)
        if delivery.status == "delivered"
        else 0
    )

    return OwnerCorrectionResponse(
        delivery=DeliveryOut(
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
        ),
        correction=DeliveryCorrectionOut(
            id=correction.id,
            delivery_id=correction.delivery_id,
            household_id=household.id,
            household_name=household.household_name,
            delivery_date=delivery.delivery_date,
            original_status=correction.original_status,
            corrected_status=correction.corrected_status,
            correction_reason=correction.correction_reason,
            owner_user_id=correction.owner_user_id,
            owner_name=current_user.name,
            corrected_at=correction.corrected_at,
        ),
    )


@router.get("/corrections", response_model=list[DeliveryCorrectionOut])
def list_owner_corrections(db: Session = Depends(get_db)) -> list[DeliveryCorrectionOut]:
    """Return immutable delivery correction audit history newest first."""
    rows = db.execute(
        select(DeliveryCorrection, Delivery, Household, User)
        .join(Delivery, DeliveryCorrection.delivery_id == Delivery.id)
        .join(Household, Delivery.household_id == Household.id)
        .join(User, DeliveryCorrection.owner_user_id == User.id)
        .order_by(DeliveryCorrection.corrected_at.desc())
    ).all()

    return [
        DeliveryCorrectionOut(
            id=correction.id,
            delivery_id=correction.delivery_id,
            household_id=household.id,
            household_name=household.household_name,
            delivery_date=delivery.delivery_date,
            original_status=correction.original_status,
            corrected_status=correction.corrected_status,
            correction_reason=correction.correction_reason,
            owner_user_id=correction.owner_user_id,
            owner_name=owner.name,
            corrected_at=correction.corrected_at,
        )
        for correction, delivery, household, owner in rows
    ]


@router.get("/messages", response_model=list[MessageOut])
def list_owner_messages(db: Session = Depends(get_db)) -> list[MessageOut]:
    """Return all household messages and missed-delivery complaints newest first."""
    rows = db.execute(
        select(Message, Household.household_name)
        .join(Household, Message.household_id == Household.id)
        .order_by(Message.created_at.desc())
    ).all()

    return [
        MessageOut(
            id=msg.id,
            household_id=msg.household_id,
            household_name=household_name,
            delivery_id=msg.delivery_id,
            delivery_date=msg.delivery_date,
            message=msg.message,
            message_type=msg.message_type,
            status=msg.status,
            created_at=msg.created_at,
        )
        for msg, household_name in rows
    ]


@router.patch("/messages/{message_id}", response_model=MessageOut)
def update_owner_message_status(
    message_id: uuid.UUID,
    payload: MessageStatusUpdateRequest,
    db: Session = Depends(get_db),
) -> MessageOut:
    """Update a household message status (open / under_review / resolved)."""
    msg = db.get(Message, message_id)
    if msg is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Message not found.",
        )

    msg.status = payload.status
    db.commit()
    db.refresh(msg)
    household = db.get(Household, msg.household_id)
    return MessageOut(
        id=msg.id,
        household_id=msg.household_id,
        household_name=household.household_name if household else None,
        delivery_id=msg.delivery_id,
        delivery_date=msg.delivery_date,
        message=msg.message,
        message_type=msg.message_type,
        status=msg.status,
        created_at=msg.created_at,
    )


@router.post("/ai-whatsapp/preview", response_model=AiPausePreviewResponse)
def preview_owner_whatsapp_message(
    payload: OwnerWhatsappPreviewRequest,
    current_user: User = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
) -> AiPausePreviewResponse:
    """Parse a pasted WhatsApp pause/resume message for a selected household without saving."""
    household = db.get(Household, payload.household_id)
    if household is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Household not found.",
        )
    return preview_ai_pause_request(
        db=db,
        household=household,
        actor=current_user,
        raw_message=payload.message,
    )


@router.post(
    "/ai-whatsapp/confirm",
    response_model=AiPauseConfirmResponse,
    status_code=status.HTTP_201_CREATED,
)
def confirm_owner_whatsapp_message(
    payload: OwnerWhatsappConfirmRequest,
    current_user: User = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
) -> AiPauseConfirmResponse:
    """Apply an owner-confirmed pause/resume extracted from a pasted WhatsApp message."""
    household = db.get(Household, payload.household_id)
    if household is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Household not found.",
        )
    pause, msg = confirm_ai_pause_request(
        db=db,
        household=household,
        actor=current_user,
        payload=payload,
    )
    return AiPauseConfirmResponse(
        intent=payload.intent,
        pause=PauseOut(
            id=pause.id,
            household_id=pause.household_id,
            start_date=pause.start_date,
            end_date=pause.end_date,
            created_at=pause.created_at,
            cancelled_at=pause.cancelled_at,
            is_active=pause.cancelled_at is None,
        ),
        message_id=msg.id,
    )
