"""Gemini Interactions API pause/resume extraction and backend validation service."""

import time as time_module
from collections import defaultdict, deque
from datetime import date, datetime
from threading import Lock

from fastapi import HTTPException, status
from google import genai
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Household, Message, PausePeriod, User
from app.schemas import (
    AiPauseConfirmRequest,
    AiPausePreviewResponse,
    GeminiPauseExtraction,
)
from app.services.pauses import (
    create_pause_period,
    pauses_overlap,
    resume_pause_period,
    validate_cutoff_for_date,
)
from app.services.status import now_ist

MAX_AI_REQUESTS_PER_WINDOW = 15
RATE_LIMIT_WINDOW_SECONDS = 600
_rate_limit_buckets: dict[str, deque[float]] = defaultdict(deque)
_rate_limit_lock = Lock()


def reset_ai_rate_limits() -> None:
    """Clear in-memory rate-limit counters (intended for unit tests)."""
    with _rate_limit_lock:
        _rate_limit_buckets.clear()


def enforce_ai_rate_limit(user_key: str) -> None:
    """Apply a simple per-user sliding-window request limit for cost control."""
    now = time_module.monotonic()
    with _rate_limit_lock:
        bucket = _rate_limit_buckets[user_key]
        while bucket and now - bucket[0] > RATE_LIMIT_WINDOW_SECONDS:
            bucket.popleft()
        if len(bucket) >= MAX_AI_REQUESTS_PER_WINDOW:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many AI assistant requests. Please wait a few minutes or use the manual form.",
            )
        bucket.append(now)


def call_gemini_pause_parser(message: str, reference_today: date) -> GeminiPauseExtraction:
    """Invoke Gemini Interactions API with structured JSON output and Pydantic validation."""
    settings = get_settings()
    api_key = (settings.gemini_api_key or "").strip()
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI assistant is currently unavailable. Please use the manual pause form.",
        )

    system_instruction = (
        "You extract milk delivery pause or resume requests into strict JSON. "
        f"Today's business date in Asia/Kolkata is {reference_today.isoformat()}. "
        "Rules:\n"
        "1. Only choose intent from 'pause', 'resume', or 'unclear'.\n"
        "2. For 'pause': return pause_start_date (YYYY-MM-DD) and pause_end_date (YYYY-MM-DD). "
        "If the customer asks to stop delivery for a single day (e.g. 'stop milk tomorrow'), "
        "set both pause_start_date and pause_end_date to that single date and is_indefinite_pause=false.\n"
        "3. Only set is_indefinite_pause=true and pause_end_date=null if the customer explicitly "
        "asks to pause indefinitely / until further notice / until I resume.\n"
        "4. If a pause request specifies a start date without an end date and does not clearly say "
        "until resumed/indefinitely, set pause_end_date=null, is_indefinite_pause=false, "
        "needs_clarification=true, and ask for the end date in clarification_question.\n"
        "5. For 'resume': set resume_date (YYYY-MM-DD) and leave pause_start_date/pause_end_date null.\n"
        "6. Never guess ambiguous dates. If dates are missing or ambiguous, set intent='unclear', "
        "needs_clarification=true, and write a brief clarification_question."
    )

    try:
        client = genai.Client(
            api_key=api_key,
            http_options={"timeout": settings.gemini_timeout_seconds},
        )
        interaction = client.interactions.create(
            model=settings.gemini_model,
            system_instruction=system_instruction,
            input=message,
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": GeminiPauseExtraction.model_json_schema(),
            },
            store=False,
        )
        raw_text = interaction.output_text
        if not raw_text:
            raise ValueError("Empty AI response.")
        return GeminiPauseExtraction.model_validate_json(raw_text)
    except HTTPException:
        raise
    except (ValidationError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI assistant returned an unreadable response. Please use the manual pause form.",
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI assistant is temporarily unavailable. Please use the manual pause form.",
        )


def _find_matching_active_pauses(
    db: Session,
    household_id,
    resume_date: date,
) -> list[PausePeriod]:
    active_pauses = list(
        db.scalars(
            select(PausePeriod)
            .where(
                PausePeriod.household_id == household_id,
                PausePeriod.cancelled_at.is_(None),
            )
            .order_by(PausePeriod.start_date.asc())
        )
    )
    return [p for p in active_pauses if p.end_date is None or resume_date <= p.end_date]


def preview_ai_pause_request(
    db: Session,
    household: Household,
    actor: User,
    raw_message: str,
    current_ist: datetime | None = None,
) -> AiPausePreviewResponse:
    """Parse natural-language pause/resume request and validate rules without writing to DB."""
    enforce_ai_rate_limit(str(actor.id))
    reference_now = current_ist or now_ist()
    extracted = call_gemini_pause_parser(raw_message, reference_now.date())

    if extracted.intent == "unclear" or extracted.needs_clarification:
        question = extracted.clarification_question or (
            "Please specify the exact dates you want to pause or resume milk delivery."
        )
        return AiPausePreviewResponse(
            intent=extracted.intent,
            pause_start_date=extracted.pause_start_date,
            pause_end_date=extracted.pause_end_date,
            is_indefinite_pause=extracted.is_indefinite_pause,
            resume_date=extracted.resume_date,
            needs_clarification=True,
            clarification_question=question,
            can_confirm=False,
        )

    if extracted.intent == "pause":
        if extracted.pause_start_date is None:
            return AiPausePreviewResponse(
                intent="unclear",
                needs_clarification=True,
                clarification_question="Please specify the start date for your pause.",
                can_confirm=False,
            )

        if extracted.pause_end_date is None and not extracted.is_indefinite_pause:
            return AiPausePreviewResponse(
                intent="pause",
                pause_start_date=extracted.pause_start_date,
                pause_end_date=None,
                is_indefinite_pause=False,
                needs_clarification=True,
                clarification_question=(
                    f"Did you mean to pause only on {extracted.pause_start_date.isoformat()}, "
                    "until a specific end date, or until you resume?"
                ),
                can_confirm=False,
            )

        if not household.is_active:
            return AiPausePreviewResponse(
                intent="pause",
                pause_start_date=extracted.pause_start_date,
                pause_end_date=extracted.pause_end_date,
                is_indefinite_pause=extracted.is_indefinite_pause,
                can_confirm=False,
                validation_error="Inactive households cannot schedule new pauses.",
            )

        if (
            extracted.pause_end_date is not None
            and extracted.pause_end_date < extracted.pause_start_date
        ):
            return AiPausePreviewResponse(
                intent="pause",
                pause_start_date=extracted.pause_start_date,
                pause_end_date=extracted.pause_end_date,
                is_indefinite_pause=extracted.is_indefinite_pause,
                can_confirm=False,
                validation_error="Pause end_date cannot be earlier than start_date.",
            )

        if extracted.pause_start_date < household.start_date:
            return AiPausePreviewResponse(
                intent="pause",
                pause_start_date=extracted.pause_start_date,
                pause_end_date=extracted.pause_end_date,
                is_indefinite_pause=extracted.is_indefinite_pause,
                can_confirm=False,
                validation_error="Pause start_date cannot be before household start_date.",
            )

        try:
            validate_cutoff_for_date(extracted.pause_start_date, reference_now)
        except HTTPException as exc:
            return AiPausePreviewResponse(
                intent="pause",
                pause_start_date=extracted.pause_start_date,
                pause_end_date=extracted.pause_end_date,
                is_indefinite_pause=extracted.is_indefinite_pause,
                can_confirm=False,
                validation_error=str(exc.detail),
            )

        active_pauses = list(
            db.scalars(
                select(PausePeriod).where(
                    PausePeriod.household_id == household.id,
                    PausePeriod.cancelled_at.is_(None),
                )
            )
        )
        for existing in active_pauses:
            if pauses_overlap(
                extracted.pause_start_date,
                extracted.pause_end_date,
                existing.start_date,
                existing.end_date,
            ):
                return AiPausePreviewResponse(
                    intent="pause",
                    pause_start_date=extracted.pause_start_date,
                    pause_end_date=extracted.pause_end_date,
                    is_indefinite_pause=extracted.is_indefinite_pause,
                    can_confirm=False,
                    validation_error="This pause overlaps with an existing active pause period.",
                )

        return AiPausePreviewResponse(
            intent="pause",
            pause_start_date=extracted.pause_start_date,
            pause_end_date=extracted.pause_end_date,
            is_indefinite_pause=extracted.is_indefinite_pause,
            needs_clarification=False,
            can_confirm=True,
        )

    # intent == "resume"
    if extracted.resume_date is None:
        return AiPausePreviewResponse(
            intent="unclear",
            needs_clarification=True,
            clarification_question="Please specify the date you want milk delivery to resume.",
            can_confirm=False,
        )

    try:
        validate_cutoff_for_date(extracted.resume_date, reference_now)
    except HTTPException as exc:
        return AiPausePreviewResponse(
            intent="resume",
            resume_date=extracted.resume_date,
            can_confirm=False,
            validation_error=str(exc.detail),
        )

    matching = _find_matching_active_pauses(db, household.id, extracted.resume_date)
    if len(matching) == 0:
        return AiPausePreviewResponse(
            intent="resume",
            resume_date=extracted.resume_date,
            needs_clarification=True,
            clarification_question="No active pause was found covering or starting on/after that resume date.",
            validation_error="No matching active pause found for that resume date.",
            can_confirm=False,
        )
    if len(matching) > 1:
        return AiPausePreviewResponse(
            intent="resume",
            resume_date=extracted.resume_date,
            needs_clarification=True,
            clarification_question=(
                "Multiple active pauses could be affected. Please select the specific pause "
                "from your Pause Periods list."
            ),
            validation_error="Multiple active pauses matched.",
            can_confirm=False,
        )

    target = matching[0]
    summary = f"{target.start_date.isoformat()} to {target.end_date.isoformat() if target.end_date else 'Until resumed'}"
    return AiPausePreviewResponse(
        intent="resume",
        resume_date=extracted.resume_date,
        needs_clarification=False,
        can_confirm=True,
        target_pause_summary=summary,
    )


def confirm_ai_pause_request(
    db: Session,
    household: Household,
    actor: User,
    payload: AiPauseConfirmRequest,
    current_ist: datetime | None = None,
) -> tuple[PausePeriod, Message]:
    """Re-validate all rules against PostgreSQL and atomically persist pause/resume + message."""
    reference_now = current_ist or now_ist()

    if payload.intent == "pause":
        if payload.pause_start_date is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="pause_start_date is required to confirm a pause.",
            )
        if payload.pause_end_date is None and not payload.is_indefinite_pause:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="pause_end_date is required unless an indefinite pause was explicitly requested.",
            )

        msg = Message(
            household_id=household.id,
            delivery_id=None,
            delivery_date=None,
            message=payload.original_message,
            message_type="pause_request",
            status="resolved",
        )
        db.add(msg)
        db.flush()

        try:
            pause = create_pause_period(
                db=db,
                household=household,
                actor=actor,
                start_date=payload.pause_start_date,
                end_date=payload.pause_end_date,
                current_ist=reference_now,
                message_id=msg.id,
                commit=False,
            )
            db.commit()
            db.refresh(pause)
            db.refresh(msg)
            return pause, msg
        except Exception:
            db.rollback()
            raise

    # intent == "resume"
    if payload.resume_date is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="resume_date is required to confirm a resume request.",
        )

    validate_cutoff_for_date(payload.resume_date, reference_now)
    matching = _find_matching_active_pauses(db, household.id, payload.resume_date)
    if len(matching) == 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No matching active pause found or this resume action has already been applied.",
        )
    if len(matching) > 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Multiple active pauses matched; please resume the specific pause from the list.",
        )

    target_pause = matching[0]
    msg = Message(
        household_id=household.id,
        delivery_id=None,
        delivery_date=None,
        message=payload.original_message,
        message_type="pause_request",
        status="resolved",
    )
    db.add(msg)
    db.flush()

    try:
        # Preserve original pause.message_id untouched when resuming!
        updated_pause = resume_pause_period(
            db=db,
            pause=target_pause,
            resume_date=payload.resume_date,
            current_ist=reference_now,
            commit=False,
        )
        db.commit()
        db.refresh(updated_pause)
        db.refresh(msg)
        return updated_pause, msg
    except Exception:
        db.rollback()
        raise
