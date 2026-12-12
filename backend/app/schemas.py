"""Pydantic request and response schemas for Gokula MilkFlow API."""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class HealthResponse(BaseModel):
    """Response payload for GET /health."""

    status: str
    backend: str
    database: str
    detail: str | None = None


class LoginRequest(BaseModel):
    """Phone + PIN login credentials."""

    phone: str = Field(min_length=1, max_length=20)
    pin: str = Field(min_length=1, max_length=20)

    @field_validator("phone", "pin")
    @classmethod
    def strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be empty.")
        return cleaned


class UserOut(BaseModel):
    """Public user representation (never includes pin_hash)."""

    id: uuid.UUID
    name: str
    phone: str
    role: Literal["household", "staff", "owner"]
    household_id: uuid.UUID | None = None
    household_name: str | None = None


class TokenResponse(BaseModel):
    """JWT login response."""

    access_token: str
    token_type: str = "bearer"
    user: UserOut


class PauseCreateRequest(BaseModel):
    """Request to create an inclusive pause window."""

    start_date: date
    end_date: date | None = None


class PauseResumeRequest(BaseModel):
    """Request to resume deliveries starting on resume_date."""

    resume_date: date


class GeminiPauseExtraction(BaseModel):
    """Strict structured JSON schema expected from Gemini GenerateContent."""

    intent: Literal["pause", "resume", "unclear"]
    pause_start_date: date | None = None
    pause_end_date: date | None = None
    is_indefinite_pause: bool = False
    resume_date: date | None = None
    needs_clarification: bool = False
    clarification_question: str | None = None


class AiPausePreviewRequest(BaseModel):
    """Natural-language pause/resume message sent for Gemini preview."""

    message: str = Field(min_length=1, max_length=500)

    @field_validator("message")
    @classmethod
    def strip_non_empty_ai_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message must not be empty.")
        return cleaned


class AiPausePreviewResponse(BaseModel):
    """Validated preview returned to the UI before customer/owner confirmation."""

    intent: Literal["pause", "resume", "unclear"]
    pause_start_date: date | None = None
    pause_end_date: date | None = None
    is_indefinite_pause: bool = False
    resume_date: date | None = None
    needs_clarification: bool = False
    clarification_question: str | None = None
    can_confirm: bool = False
    validation_error: str | None = None
    target_pause_summary: str | None = None
    evaluated_at_ist: datetime | None = None
    cutoff_at_ist: datetime | None = None


class AiPauseConfirmRequest(BaseModel):
    """Explicit confirmation payload to apply a previewed pause or resume."""

    original_message: str = Field(min_length=1, max_length=500)
    intent: Literal["pause", "resume"]
    pause_start_date: date | None = None
    pause_end_date: date | None = None
    is_indefinite_pause: bool = False
    resume_date: date | None = None

    @field_validator("original_message")
    @classmethod
    def strip_non_empty_confirm_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("original_message must not be empty.")
        return cleaned


class AiPauseConfirmResponse(BaseModel):
    """Response after atomically saving a confirmed AI pause or resume."""

    intent: Literal["pause", "resume"]
    pause: "PauseOut"
    message_id: uuid.UUID


class OwnerWhatsappPreviewRequest(BaseModel):
    """Owner request to extract pause/resume dates from a pasted WhatsApp message."""

    household_id: uuid.UUID
    message: str = Field(min_length=1, max_length=500)

    @field_validator("message")
    @classmethod
    def strip_non_empty_whatsapp_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message must not be empty.")
        return cleaned


class OwnerWhatsappConfirmRequest(AiPauseConfirmRequest):
    """Owner confirmation payload for a selected household."""

    household_id: uuid.UUID


class PauseOut(BaseModel):
    """Pause period record."""

    id: uuid.UUID
    household_id: uuid.UUID
    start_date: date
    end_date: date | None
    created_at: datetime
    cancelled_at: datetime | None
    is_active: bool


class MessageCreateRequest(BaseModel):
    """Customer missed-delivery report or general message."""

    message: str = Field(min_length=1, max_length=1000)
    message_type: Literal["missed_delivery", "pause_request", "complaint", "general"] = "missed_delivery"
    delivery_date: date | None = None
    delivery_id: uuid.UUID | None = None

    @field_validator("message")
    @classmethod
    def require_non_empty_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message must not be empty.")
        return cleaned


class MessageOut(BaseModel):
    """Customer message / complaint record."""

    id: uuid.UUID
    household_id: uuid.UUID
    household_name: str | None = None
    delivery_id: uuid.UUID | None = None
    delivery_date: date | None = None
    message: str
    message_type: str
    status: str
    created_at: datetime


class MessageStatusUpdateRequest(BaseModel):
    """Owner request to update message status."""

    status: Literal["open", "under_review", "resolved"]


class MonthlyBillSummary(BaseModel):
    """Dynamic calendar-month billing summary in integer paise and millilitres."""

    year: int
    month: int
    delivered_days: int
    not_delivered_days: int
    paused_days: int
    unmarked_days: int
    total_delivered_ml: int
    total_amount_paise: int


class DeliveryHistoryItem(BaseModel):
    """Day-by-day derived delivery status item."""

    delivery_date: date
    status: Literal["delivered", "not_delivered", "paused", "pending", "unmarked", "not_subscribed"]
    delivery_id: uuid.UUID | None = None
    quantity_ml: int
    price_per_litre_paise: int | None = None
    amount_paise: int
    not_delivered_reason: str | None = None


class CalendarDayItem(BaseModel):
    """Calendar cell item for a calendar month using strict 6 statuses + is_scheduled."""

    delivery_date: date
    status: Literal["delivered", "not_delivered", "paused", "pending", "unmarked", "not_subscribed"] | None = None
    is_scheduled: bool = False
    delivery_id: uuid.UUID | None = None
    quantity_ml: int
    price_per_litre_paise: int | None = None
    amount_paise: int = 0
    not_delivered_reason: str | None = None


class HouseholdSummaryOut(BaseModel):
    """Basic household profile."""

    id: uuid.UUID
    household_name: str
    address: str
    landmark: str | None
    daily_quantity_ml: int
    start_date: date
    is_active: bool


class CustomerDashboardResponse(BaseModel):
    """Customer dashboard response payload."""

    today_ist: date
    tomorrow_ist: date
    household: HouseholdSummaryOut
    today_status: Literal["delivered", "not_delivered", "paused", "pending", "unmarked", "not_subscribed"] | None
    tomorrow_status: Literal["paused", "not_subscribed"] | None = None
    tomorrow_is_scheduled: bool
    monthly_bill: MonthlyBillSummary
    pauses: list[PauseOut]
    calendar_days: list[CalendarDayItem]
    history: list[DeliveryHistoryItem]
    messages: list[MessageOut]


class StaffPausedHouseholdItem(BaseModel):
    """Household excluded from today's active staff route due to an active pause."""

    household_id: uuid.UUID
    household_name: str
    address: str
    landmark: str | None = None
    daily_quantity_ml: int
    pause_start_date: date
    pause_end_date: date | None = None


class StaffDeliveryItem(BaseModel):
    """Today's delivery item for staff route."""

    household_id: uuid.UUID
    household_name: str
    address: str
    landmark: str | None
    daily_quantity_ml: int
    status: Literal["pending", "delivered", "not_delivered"]
    delivery_id: uuid.UUID | None = None
    not_delivered_reason: str | None = None
    marked_at: datetime | None = None


class StaffDashboardResponse(BaseModel):
    """Today's route list for delivery staff."""

    delivery_date: date
    total_count: int
    pending_count: int
    delivered_count: int
    not_delivered_count: int
    items: list[StaffDeliveryItem]
    paused_households: list[StaffPausedHouseholdItem] = Field(default_factory=list)


class StaffMarkDeliveryRequest(BaseModel):
    """Staff request to mark today's delivery for a household."""

    household_id: uuid.UUID
    status: Literal["delivered", "not_delivered"]
    not_delivered_reason: str | None = Field(default=None, max_length=255)


class DeliveryOut(BaseModel):
    """Stored delivery record response."""

    id: uuid.UUID
    household_id: uuid.UUID
    delivery_date: date
    quantity_ml: int
    price_per_litre_paise: int
    amount_paise: int
    status: Literal["delivered", "not_delivered"]
    marked_by: uuid.UUID
    not_delivered_reason: str | None = None
    created_at: datetime
    updated_at: datetime


class OwnerHouseholdBillItem(BaseModel):
    """Household row with dynamic monthly bill for owner view."""

    household: HouseholdSummaryOut
    monthly_bill: MonthlyBillSummary


class OwnerDeliveryProofItem(BaseModel):
    """Daily delivery proof item for owner inspection."""

    household_id: uuid.UUID
    household_name: str
    address: str
    delivery_date: date
    status: Literal["delivered", "not_delivered", "paused", "pending", "unmarked", "not_subscribed"]
    delivery_id: uuid.UUID | None = None
    quantity_ml: int
    amount_paise: int
    marked_by_name: str | None = None
    not_delivered_reason: str | None = None
    updated_at: datetime | None = None
    correction_count: int = 0


class OwnerUnmarkedItem(BaseModel):
    """Past unmarked household/date item requiring owner resolution."""

    household_id: uuid.UUID
    household_name: str
    address: str
    delivery_date: date
    daily_quantity_ml: int


class OwnerCorrectionRequest(BaseModel):
    """Owner request to resolve an unmarked past date or correct an existing delivery."""

    household_id: uuid.UUID
    delivery_date: date
    corrected_status: Literal["delivered", "not_delivered"]
    correction_reason: str = Field(min_length=1, max_length=1000)
    not_delivered_reason: str | None = Field(default=None, max_length=255)

    @field_validator("correction_reason")
    @classmethod
    def require_non_empty_correction_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("correction_reason must not be empty.")
        return cleaned


class DeliveryCorrectionOut(BaseModel):
    """Immutable audit record for an owner correction."""

    id: uuid.UUID
    delivery_id: uuid.UUID
    household_id: uuid.UUID
    household_name: str
    delivery_date: date
    original_status: Literal["unmarked", "delivered", "not_delivered"]
    corrected_status: Literal["delivered", "not_delivered"]
    correction_reason: str
    owner_user_id: uuid.UUID
    owner_name: str
    corrected_at: datetime


class OwnerCorrectionResponse(BaseModel):
    """Response after resolving or correcting a delivery."""

    delivery: DeliveryOut
    correction: DeliveryCorrectionOut


class TomorrowRequirementHousehold(BaseModel):
    """Breakdown of a single household included in tomorrow's requirement."""

    household_id: uuid.UUID
    household_name: str
    daily_quantity_ml: int


class OwnerHouseholdDetailResponse(BaseModel):
    """Detailed monthly view for a single household on the owner dashboard."""

    today_ist: date
    household: HouseholdSummaryOut
    monthly_bill: MonthlyBillSummary
    pauses: list[PauseOut]
    history: list[DeliveryHistoryItem]


class OwnerDashboardResponse(BaseModel):
    """Owner summary dashboard payload."""

    today_ist: date
    tomorrow_ist: date
    active_household_count: int
    total_monthly_bill_paise: int
    tomorrow_total_ml: int
    tomorrow_household_count: int
    tomorrow_households: list[TomorrowRequirementHousehold]
    today_total_active_route: int
    today_delivered_count: int
    today_not_delivered_count: int
    today_pending_count: int
    unmarked_past_count: int
    open_messages_count: int
