"""Customer (household) API routes for dashboard, pauses, history, and messages."""

import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_roles
from app.models import Delivery, Household, Message, PausePeriod, User
from app.schemas import (
    AiPauseConfirmRequest,
    AiPauseConfirmResponse,
    AiPausePreviewRequest,
    AiPausePreviewResponse,
    CustomerDashboardResponse,
    HouseholdSummaryOut,
    MessageCreateRequest,
    MessageOut,
    PauseCreateRequest,
    PauseOut,
    PauseResumeRequest,
)
from app.services.ai_pause import confirm_ai_pause_request, preview_ai_pause_request
from app.services.billing import (
    build_calendar_days_for_month,
    build_delivery_history_for_month,
    build_monthly_bill_summary,
    parse_year_month,
)
from app.services.pauses import create_pause_period, resume_pause_period
from app.services.status import (
    derive_delivery_status,
    is_household_scheduled_for_date,
    today_ist,
)

router = APIRouter(
    prefix="/customer",
    tags=["customer"],
    dependencies=[Depends(require_roles("household"))],
)


def _pause_to_out(pause: PausePeriod) -> PauseOut:
    return PauseOut(
        id=pause.id,
        household_id=pause.household_id,
        start_date=pause.start_date,
        end_date=pause.end_date,
        created_at=pause.created_at,
        cancelled_at=pause.cancelled_at,
        is_active=pause.cancelled_at is None,
    )


def _message_to_out(message: Message, household_name: str | None = None) -> MessageOut:
    return MessageOut(
        id=message.id,
        household_id=message.household_id,
        household_name=household_name,
        delivery_id=message.delivery_id,
        delivery_date=message.delivery_date,
        message=message.message,
        message_type=message.message_type,
        status=message.status,
        created_at=message.created_at,
    )


def _get_customer_household(db: Session, current_user: User) -> Household:
    household = db.get(Household, current_user.household_id)
    if household is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Linked household not found.",
        )
    return household


@router.get("/dashboard", response_model=CustomerDashboardResponse)
def get_customer_dashboard(
    month: str | None = Query(default=None, description="Calendar month in YYYY-MM format"),
    current_user: User = Depends(require_roles("household")),
    db: Session = Depends(get_db),
) -> CustomerDashboardResponse:
    """Return customer's delivery status, tomorrow status, calendar, monthly bill, pauses, and messages."""
    household = _get_customer_household(db, current_user)
    reference_today = today_ist()
    tomorrow = reference_today + timedelta(days=1)
    year, month_num = parse_year_month(month, reference_today)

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

    messages = list(
        db.scalars(
            select(Message)
            .where(Message.household_id == household.id)
            .order_by(Message.created_at.desc())
        )
    )

    today_status = derive_delivery_status(
        target_date=reference_today,
        household=household,
        delivery_row=deliveries_by_date.get(reference_today),
        pause_periods=pauses,
        reference_today=reference_today,
    )
    tomorrow_status = derive_delivery_status(
        target_date=tomorrow,
        household=household,
        delivery_row=None,
        pause_periods=pauses,
        reference_today=reference_today,
    )
    tomorrow_is_scheduled = is_household_scheduled_for_date(household, tomorrow, pauses)

    monthly_bill = build_monthly_bill_summary(
        household=household,
        year=year,
        month=month_num,
        deliveries=deliveries,
        pause_periods=pauses,
        reference_today=reference_today,
    )
    calendar_days = build_calendar_days_for_month(
        household=household,
        year=year,
        month=month_num,
        deliveries_by_date=deliveries_by_date,
        pauses=pauses,
        reference_today=reference_today,
    )
    history = build_delivery_history_for_month(
        household=household,
        year=year,
        month=month_num,
        deliveries_by_date=deliveries_by_date,
        pauses=pauses,
        reference_today=reference_today,
    )

    return CustomerDashboardResponse(
        today_ist=reference_today,
        tomorrow_ist=tomorrow,
        household=HouseholdSummaryOut(
            id=household.id,
            household_name=household.household_name,
            address=household.address,
            landmark=household.landmark,
            daily_quantity_ml=household.daily_quantity_ml,
            start_date=household.start_date,
            is_active=household.is_active,
        ),
        today_status=today_status,
        tomorrow_status=tomorrow_status,
        tomorrow_is_scheduled=tomorrow_is_scheduled,
        monthly_bill=monthly_bill,
        pauses=[_pause_to_out(p) for p in pauses],
        calendar_days=calendar_days,
        history=history,
        messages=[_message_to_out(m, household.household_name) for m in messages],
    )


@router.post("/pauses", response_model=PauseOut, status_code=status.HTTP_201_CREATED)
def create_customer_pause(
    payload: PauseCreateRequest,
    current_user: User = Depends(require_roles("household")),
    db: Session = Depends(get_db),
) -> PauseOut:
    """Schedule a pause period for the authenticated customer's household."""
    household = _get_customer_household(db, current_user)
    pause = create_pause_period(
        db=db,
        household=household,
        actor=current_user,
        start_date=payload.start_date,
        end_date=payload.end_date,
    )
    return _pause_to_out(pause)


@router.post("/pauses/{pause_id}/resume", response_model=PauseOut)
def resume_customer_pause(
    pause_id: uuid.UUID,
    payload: PauseResumeRequest,
    current_user: User = Depends(require_roles("household")),
    db: Session = Depends(get_db),
) -> PauseOut:
    """Resume deliveries for a pause belonging to the authenticated customer's household."""
    pause = db.get(PausePeriod, pause_id)
    if pause is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pause period not found.",
        )
    if pause.household_id != current_user.household_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only manage pauses for your own household.",
        )

    updated = resume_pause_period(db=db, pause=pause, resume_date=payload.resume_date)
    return _pause_to_out(updated)


@router.post("/ai-pause/preview", response_model=AiPausePreviewResponse)
def preview_customer_ai_pause(
    payload: AiPausePreviewRequest,
    current_user: User = Depends(require_roles("household")),
    db: Session = Depends(get_db),
) -> AiPausePreviewResponse:
    """Use Gemini to parse a pause/resume message and preview validated dates without saving."""
    household = _get_customer_household(db, current_user)
    return preview_ai_pause_request(
        db=db,
        household=household,
        actor=current_user,
        raw_message=payload.message,
    )


@router.post(
    "/ai-pause/confirm",
    response_model=AiPauseConfirmResponse,
    status_code=status.HTTP_201_CREATED,
)
def confirm_customer_ai_pause(
    payload: AiPauseConfirmRequest,
    current_user: User = Depends(require_roles("household")),
    db: Session = Depends(get_db),
) -> AiPauseConfirmResponse:
    """Confirm and atomically save a validated AI pause/resume action and request message."""
    household = _get_customer_household(db, current_user)
    pause, msg = confirm_ai_pause_request(
        db=db,
        household=household,
        actor=current_user,
        payload=payload,
    )
    return AiPauseConfirmResponse(
        intent=payload.intent,
        pause=_pause_to_out(pause),
        message_id=msg.id,
    )


@router.get("/messages", response_model=list[MessageOut])
def list_customer_messages(
    current_user: User = Depends(require_roles("household")),
    db: Session = Depends(get_db),
) -> list[MessageOut]:
    """List messages belonging strictly to the authenticated customer's household."""
    household = _get_customer_household(db, current_user)
    messages = list(
        db.scalars(
            select(Message)
            .where(Message.household_id == household.id)
            .order_by(Message.created_at.desc())
        )
    )
    return [_message_to_out(m, household.household_name) for m in messages]


@router.post("/messages", response_model=MessageOut, status_code=status.HTTP_201_CREATED)
def create_customer_message(
    payload: MessageCreateRequest,
    current_user: User = Depends(require_roles("household")),
    db: Session = Depends(get_db),
) -> MessageOut:
    """Report a missed delivery (with or without a delivery row) or send a message."""
    household = _get_customer_household(db, current_user)
    reference_today = today_ist()
    effective_delivery_date = payload.delivery_date

    if payload.delivery_id is not None:
        delivery = db.get(Delivery, payload.delivery_id)
        if delivery is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Referenced delivery record not found.",
            )
        if delivery.household_id != household.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only reference deliveries for your own household.",
            )
        if effective_delivery_date is not None and effective_delivery_date != delivery.delivery_date:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="delivery_date does not match the referenced delivery record.",
            )
        effective_delivery_date = delivery.delivery_date

    if payload.message_type == "missed_delivery" and effective_delivery_date is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="delivery_date is required when reporting a missed delivery.",
        )

    if effective_delivery_date is not None and effective_delivery_date > reference_today:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot report a missed delivery for a future date.",
        )

    record = Message(
        household_id=household.id,
        delivery_id=payload.delivery_id,
        delivery_date=effective_delivery_date,
        message=payload.message,
        message_type=payload.message_type,
        status="open",
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return _message_to_out(record, household.household_name)
