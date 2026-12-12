"""Gemini GenerateContent pause/resume extraction and backend validation service."""

import asyncio
import json
import logging
import re
import time as time_module
from collections import defaultdict, deque
from calendar import month_abbr, month_name
from datetime import date, datetime, timedelta
from threading import Lock

from fastapi import HTTPException, status
from google import genai
from google.genai import errors, types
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
    cutoff_for_date,
    pauses_overlap,
    resume_pause_period,
    validate_cutoff_for_date,
)
from app.services.status import as_ist, now_ist

MAX_AI_REQUESTS_PER_WINDOW = 15
RATE_LIMIT_WINDOW_SECONDS = 600
_rate_limit_buckets: dict[str, deque[float]] = defaultdict(deque)
_rate_limit_lock = Lock()
logger = logging.getLogger(__name__)

_MONTHS = {name.lower(): number for number in range(1, 13)
           for name in (month_name[number], month_abbr[number])}
_MONTH_PATTERN = "|".join(sorted(_MONTHS, key=len, reverse=True))
_NAMED_RANGE = re.compile(
    rf"\b(?P<between>between\s+)?(?P<sm>{_MONTH_PATTERN})\s+"
    r"(?P<sd>\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(?P<sy>\d{4}))?\s*"
    rf"(?P<separator>to|through|until|and|[-–—])\s*(?:(?P<em>{_MONTH_PATTERN})\s+)?"
    r"(?P<ed>\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(?P<ey>\d{4}))?\b", re.I,
)
_ISO_RANGE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\s*(?:to|through|until|[-–—])\s*"
                        r"(\d{4}-\d{2}-\d{2})\b", re.I)
_RANGE_QUESTION = "Please confirm both the start and end dates of your pause; I could not reliably match the full date range."
_SINGLE_TOMORROW_PAUSE = re.compile(
    r"(?:please\s+)?(?:stop|pause)\s+(?:my\s+)?milk(?:\s+delivery)?\s+(?:for\s+)?tomorrow[.!]?",
    re.I,
)


def _range_mismatch(message: str, start: date | None, end: date | None) -> bool:
    """Cross-check explicit date evidence; never fill in or guess a missing date."""
    explicit_range = False
    for match in _ISO_RANGE.finditer(message):
        explicit_range = True
        if start is None or end is None or (start.isoformat(), end.isoformat()) != match.groups():
            return True
    for match in _NAMED_RANGE.finditer(message):
        if match["separator"].lower() == "and" and not match["between"]:
            continue  # Two separate days are not necessarily an inclusive range.
        explicit_range = True
        if start is None or end is None:
            return True
        for value, month, day, year in (
            (start, match["sm"], match["sd"], match["sy"]),
            (end, match["em"] or match["sm"], match["ed"], match["ey"]),
        ):
            if ((value.month, value.day) != (_MONTHS[month.lower()], int(day))
                    or (year is not None and value.year != int(year))):
                return True
    # Even an unsupported/relative range must not silently become a single day.
    range_language = re.search(r"\bfrom\b.+\b(?:to|through|until)\b|\bbetween\b.+\band\b",
                               message, re.I)
    return bool(not explicit_range and range_language
                and (start is None or end is None or start == end))


def _log_gemini_failure(exc: Exception, api_key: str) -> None:
    """Log selected diagnostics, never request headers, prompts or validation inputs."""
    exception_type = type(exc).__name__
    provider_status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    body = getattr(exc, "body", None) or getattr(exc, "details", None)
    if isinstance(body, str):
        try:
            body = json.loads(body)
        except ValueError:
            body = None
    error = body.get("error", body) if isinstance(body, dict) else {}
    if not isinstance(error, dict):
        error = {}
    # Only Google's error message/status are selected; do not serialize the exception.
    detail = str(error.get("message") or "No provider error message available.")
    if api_key:
        detail = detail.replace(api_key, "[REDACTED]")
    detail = re.sub(r"AIza[\w-]+", "[REDACTED]", detail)
    detail = re.sub(
        r"(?i)((?:api[_-]?key|key|authorization|token)\s*[=:]\s*)[^\s&,;]+",
        r"\1[REDACTED]", detail,
    )
    detail = re.sub(r"(?i)bearer\s+[^\s,;]+", "Bearer [REDACTED]", detail)
    diagnostic = (exception_type + " " + str(error.get("status", "")) + " " + detail).lower()
    if "timeout" in diagnostic or isinstance(exc, TimeoutError):
        category = "timeout"
    elif provider_status in (401, 403) or "api_key_invalid" in diagnostic:
        category = "authentication"
    elif provider_status == 429:
        category = "quota"
    elif provider_status == 404 or ("model" in diagnostic and "not found" in diagnostic):
        category = "model_availability"
    elif provider_status in (400, 422):
        category = "request_format"
    elif isinstance(exc, (ValidationError, ValueError)):
        category = "response_validation"
    elif "connection" in diagnostic:
        category = "connection"
    elif isinstance(provider_status, int) and provider_status >= 500:
        category = "provider_unavailable"
    else:
        category = "provider_or_sdk"
    logger.warning(
        "Gemini pause parser failed: exception_type=%s provider_status=%s category=%s detail=%s",
        exception_type, provider_status, category, " ".join(detail.split())[:1000],
    )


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


async def _generate_pause_json(api_key: str, model: str, message: str,
                               system_instruction: str, timeout_seconds: float) -> str | None:
    """One cancellable deadline covers requests and the single transient-error retry."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_seconds
    async with asyncio.timeout(timeout_seconds):
        with genai.Client(api_key=api_key, http_options={
            "timeout": max(1, int(timeout_seconds * 1000)),
            # Disable SDK retries: this service controls exactly which errors to retry.
            "retry_options": {"attempts": 1},
        }) as sync_client:
            async with sync_client.aio as client:
                for attempt in range(2):
                    remaining = deadline - loop.time()
                    if remaining <= 0:
                        raise TimeoutError("AI preview deadline exceeded.")
                    try:
                        response = await client.models.generate_content(
                            model=model,
                            contents=message,
                            config=types.GenerateContentConfig(
                                system_instruction=system_instruction,
                                response_mime_type="application/json",
                                response_schema=GeminiPauseExtraction,
                                thinking_config=types.ThinkingConfig(thinking_level="LOW"),
                                http_options=types.HttpOptions(
                                    timeout=max(1, int(remaining * 1000)),
                                    retry_options=types.HttpRetryOptions(attempts=1),
                                ),
                            ),
                        )
                        return response.text
                    except errors.APIError as exc:
                        backoff = 0.5
                        if (attempt != 0 or exc.code not in (503, 504)
                                or deadline - loop.time() <= backoff):
                            raise
                        _log_gemini_failure(exc, api_key)
                        logger.info("Retrying Gemini pause parser once after transient provider error")
                        await asyncio.sleep(backoff)
    raise TimeoutError("AI preview deadline exceeded.")


def call_gemini_pause_parser(message: str, reference_today: date) -> GeminiPauseExtraction:
    """Invoke GenerateContent with structured JSON output and Pydantic validation."""
    settings = get_settings()
    api_key = (settings.gemini_api_key or "").strip()
    if not api_key:
        logger.warning("Gemini pause parser unavailable: category=missing_api_key")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI assistant is currently unavailable. Please use the manual pause form.",
        )

    system_instruction = (
        "You extract milk delivery pause or resume requests into strict JSON. "
        f"Today's business date in Asia/Kolkata is {reference_today.isoformat()}. "
        f"Tomorrow is {(reference_today + timedelta(days=1)).isoformat()} in Asia/Kolkata. "
        "Rules:\n"
        "1. Only choose intent from 'pause', 'resume', or 'unclear'.\n"
        "2. For 'pause': return pause_start_date (YYYY-MM-DD) and pause_end_date (YYYY-MM-DD). "
        "If the customer asks to stop delivery for a single day (e.g. 'stop milk tomorrow'), "
        "set both pause_start_date and pause_end_date to that single date and is_indefinite_pause=false.\n"
        "For a range ('from X to Y', 'between X and Y', or 'X through Y'), preserve BOTH "
        "endpoints as an inclusive pause. Travelling implies pausing delivery during that range. "
        "For example, 'travelling from December 15 to December 18' means December 15 through "
        "December 18, never December 18 alone. Use the business reference date to resolve the year. "
        "If either endpoint or its year is uncertain, set needs_clarification=true and ask; "
        "never collapse a range into one day or silently drop an endpoint.\n"
        "3. Only set is_indefinite_pause=true and pause_end_date=null if the customer explicitly "
        "asks to pause indefinitely / until further notice / until I resume.\n"
        "4. If a pause request specifies a start date without an end date and does not clearly say "
        "until resumed/indefinitely, set pause_end_date=null, is_indefinite_pause=false, "
        "needs_clarification=true, and ask for the end date in clarification_question.\n"
        "5. For 'resume': set resume_date (YYYY-MM-DD) and leave pause_start_date/pause_end_date null.\n"
        "6. Never guess ambiguous dates. If dates are missing or ambiguous, set intent='unclear', "
        "needs_clarification=true, and write a brief clarification_question."
    )

    started = time_module.monotonic()
    try:
        raw_text = asyncio.run(_generate_pause_json(
            api_key, settings.gemini_model, message, system_instruction,
            settings.gemini_timeout_seconds,
        ))
        if not raw_text:
            raise ValueError("Empty AI response.")
        extracted = GeminiPauseExtraction.model_validate_json(raw_text)
        if (extracted.intent == "pause" and not extracted.needs_clarification
                and _SINGLE_TOMORROW_PAUSE.fullmatch(message.strip())):
            # This exact single-day phrase has one date, anchored only to the backend clock.
            tomorrow = reference_today + timedelta(days=1)
            extracted = extracted.model_copy(update={
                "pause_start_date": tomorrow, "pause_end_date": tomorrow,
                "is_indefinite_pause": False, "resume_date": None,
            })
        if extracted.intent != "unclear" and _range_mismatch(
            message, extracted.pause_start_date, extracted.pause_end_date,
        ):
            return GeminiPauseExtraction(intent="unclear", needs_clarification=True,
                                         clarification_question=_RANGE_QUESTION)
        return extracted
    except HTTPException:
        raise
    except (ValidationError, ValueError) as exc:
        _log_gemini_failure(exc, api_key)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI assistant returned an unreadable response. Please use the manual pause form.",
        )
    except Exception as exc:
        _log_gemini_failure(exc, api_key)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI assistant could not complete the preview in time or is temporarily unavailable. Please retry or use the manual pause form.",
        )
    finally:
        logger.info("Gemini pause parser finished: elapsed_seconds=%.3f",
                    time_module.monotonic() - started)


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
    """Use one normalized backend clock for extraction, validation and displayed context."""
    reference_now = as_ist(current_ist if current_ist is not None else now_ist())
    preview = _build_ai_pause_preview(db, household, actor, raw_message, reference_now)
    target_date = preview.pause_start_date if preview.intent == "pause" else preview.resume_date
    return preview.model_copy(update={
        "evaluated_at_ist": reference_now,
        "cutoff_at_ist": cutoff_for_date(target_date) if target_date is not None else None,
    })


def _build_ai_pause_preview(
    db: Session,
    household: Household,
    actor: User,
    raw_message: str,
    reference_now: datetime,
) -> AiPausePreviewResponse:
    """Parse natural-language pause/resume request and validate rules without writing to DB."""
    enforce_ai_rate_limit(str(actor.id))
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
    reference_now = as_ist(current_ist if current_ist is not None else now_ist())

    if _range_mismatch(payload.original_message, payload.pause_start_date, payload.pause_end_date):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=_RANGE_QUESTION)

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
