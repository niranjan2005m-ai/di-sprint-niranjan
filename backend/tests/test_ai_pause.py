"""Mocked Gemini AI Pause Assistant tests covering validation, security, and fallbacks."""

import asyncio
import json
import time
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import UUID

import httpx
import pytest
from google import genai
from sqlalchemy import func, select

from app.config import BUSINESS_TIMEZONE, get_settings
from app.models import Household, Message, PausePeriod
from app.schemas import GeminiPauseExtraction


def _mock_gemini_transport(monkeypatch, handler):
    """Exercise the installed SDK's serialization, response parsing and exceptions."""
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-gemini-key")
    monkeypatch.setenv("GEMINI_TIMEOUT_SECONDS", "15")
    get_settings.cache_clear()
    real_client = genai.Client

    def make_client(**kwargs):
        kwargs["http_options"]["httpx_async_client"] = httpx.AsyncClient(
            transport=httpx.MockTransport(handler),
        )
        assert kwargs["http_options"]["retry_options"] == {"attempts": 1}
        assert kwargs["http_options"]["timeout"] == max(1, int(get_settings().gemini_timeout_seconds * 1000))
        return real_client(**kwargs)

    monkeypatch.setattr("app.services.ai_pause.genai.Client", make_client)


def _content_response(text):
    return httpx.Response(200, json={"candidates": [{
        "content": {"role": "model", "parts": [{"text": text}]}, "finishReason": "STOP",
    }]})


def _request_prompt(body):
    return body["contents"][0]["parts"][0]["text"]


def _request_instruction(body):
    return body["systemInstruction"]["parts"][0]["text"]


def test_installed_sdk_structured_extraction_and_timeout(monkeypatch):
    from app.services.ai_pause import call_gemini_pause_parser

    extraction = {
        "intent": "pause", "pause_start_date": "2026-12-15",
        "pause_end_date": "2026-12-18", "needs_clarification": False,
    }
    requests = []

    def handler(request):
        requests.append(request)
        body = json.loads(request.content)
        assert request.url.path.endswith(f"/models/{get_settings().gemini_model}:generateContent")
        assert "store" not in body and "cachedContent" not in body
        config = body["generationConfig"]
        assert config["thinkingConfig"] == {"thinking_level": "LOW"}
        assert config["responseMimeType"] == "application/json"
        schema = config["responseSchema"]
        assert schema["type"] == "OBJECT"
        assert schema["properties"]["intent"]["enum"] == ["pause", "resume", "unclear"]
        assert schema["properties"]["pause_start_date"]["format"] == "date"
        assert "2026-12-11" in _request_instruction(body)
        # Client initialization consumes some of the total 15-second deadline.
        timeouts = request.extensions["timeout"]
        assert 1.0 < timeouts["read"] <= 15.0
        assert set(timeouts.values()) == {timeouts["read"]}
        assert "timeout" not in body
        return _content_response(json.dumps(extraction))

    _mock_gemini_transport(monkeypatch, handler)
    result = call_gemini_pause_parser("Pause December 15 to 18", date(2026, 12, 11))
    assert result.pause_start_date == date(2026, 12, 15)
    assert result.pause_end_date == date(2026, 12, 18)
    assert len(requests) == 1


@pytest.mark.parametrize("provider_status,category,message", [
    (400, "request_format", "Invalid response_format"),
    (401, "authentication", "Invalid API key"),
    (403, "authentication", "Permission denied"),
    (404, "model_availability", "Model not found"),
    (429, "quota", "Quota exhausted"),
    (503, "provider_unavailable", "Model is currently experiencing high demand"),
    (None, "timeout", "Request timed out"),
])
def test_provider_failures_are_logged_safely_and_leave_manual_forms_working(
    client, seeded_db, monkeypatch, caplog, provider_status, category, message,
):
    for module in ("ai_pause", "pauses"):
        monkeypatch.setattr(
            f"app.services.{module}.now_ist",
            lambda: datetime(2026, 12, 11, 10, 0, tzinfo=BUSINESS_TIMEZONE),
        )

    attempts = []

    def handler(request):
        attempts.append(request)
        if provider_status is None:
            raise httpx.ReadTimeout("private transport details", request=request)
        return httpx.Response(provider_status, json={"error": {
            "message": message + " key=fake-test-gemini-key",
            "code": provider_status,
        }})

    _mock_gemini_transport(monkeypatch, handler)
    headers = _login(client, "0000000101", "1234")
    before = {model: seeded_db.scalar(select(func.count(model.id)))
              for model in (PausePeriod, Message)}
    response = client.post("/customer/ai-pause/preview", headers=headers,
                           json={"message": "Pause December 16 to 17"})
    assert response.status_code == 503
    assert "manual pause form" in response.json()["detail"]
    assert message not in response.text
    assert "fake-test-gemini-key" not in response.text + caplog.text
    assert "private transport details" not in caplog.text
    assert f"category={category}" in caplog.text
    assert f"provider_status={provider_status}" in caplog.text
    assert "exception_type=" in caplog.text
    assert len(attempts) == (2 if provider_status == 503 else 1)
    if provider_status is not None:
        assert message in caplog.text
    for model, count in before.items():
        assert seeded_db.scalar(select(func.count(model.id))) == count

    manual = client.post("/customer/pauses", headers=headers,
                         json={"start_date": "2026-12-16", "end_date": "2026-12-17"})
    assert manual.status_code == 201
    resumed = client.post(f"/customer/pauses/{manual.json()['id']}/resume", headers=headers,
                          json={"resume_date": "2026-12-17"})
    assert resumed.status_code == 200


@pytest.mark.parametrize("raw", ["", "NOT JSON", '{"intent":"delete"}',
                                 '{"intent":"pause","pause_start_date":"bad-date"}'])
def test_invalid_extractions_do_not_log_model_output(monkeypatch, caplog, raw):
    from fastapi import HTTPException
    from app.services.ai_pause import call_gemini_pause_parser

    _mock_gemini_response(monkeypatch, raw)
    with pytest.raises(HTTPException) as raised:
        call_gemini_pause_parser("Pause milk", date(2026, 12, 11))
    assert raised.value.status_code == 502
    assert "category=response_validation" in caplog.text
    if raw:
        assert raw not in caplog.text


@pytest.mark.parametrize("message,start,end", [
    ("I am travelling from December 15 to December 18.", "2026-12-15", "2026-12-18"),
    ("Pause Dec 15–18", "2026-12-15", "2026-12-18"),
    ("Pause between December 15 and December 18", "2026-12-15", "2026-12-18"),
    ("Pause from December 30, 2026 through January 2, 2027", "2026-12-30", "2027-01-02"),
    ("Pause from 2026-12-15 to 2026-12-18", "2026-12-15", "2026-12-18"),
    ("Pause from December 15 to December 15", "2026-12-15", "2026-12-15"),
])
def test_date_range_extraction_preserves_both_endpoints(monkeypatch, message, start, end):
    from app.services.ai_pause import call_gemini_pause_parser

    def handler(request):
        body = json.loads(request.content)
        assert _request_prompt(body) == message
        assert "never collapse a range" in _request_instruction(body)
        return _content_response(json.dumps({
            "intent": "pause", "pause_start_date": start, "pause_end_date": end,
        }))

    _mock_gemini_transport(monkeypatch, handler)
    result = call_gemini_pause_parser(message, date(2026, 12, 11))
    assert result.pause_start_date.isoformat() == start
    assert result.pause_end_date.isoformat() == end
    assert result.needs_clarification is False


@pytest.mark.parametrize("start,end", [
    ("2026-12-18", "2026-12-18"), ("2026-12-15", None),
    (None, "2026-12-18"), ("2026-12-16", "2026-12-18"),
    ("2026-12-15", "2026-12-17"),
])
def test_incomplete_or_changed_range_requires_clarification(monkeypatch, start, end):
    from app.services.ai_pause import call_gemini_pause_parser

    _mock_gemini_response(monkeypatch, json.dumps({
        "intent": "pause", "pause_start_date": start, "pause_end_date": end,
        "is_indefinite_pause": end is None,
    }))
    result = call_gemini_pause_parser(
        "I am travelling from December 15 to December 18.", date(2026, 12, 11),
    )
    assert result.needs_clarification is True
    assert result.clarification_question
    assert result.pause_start_date is None
    assert result.pause_end_date is None


def test_collapsed_range_cannot_be_previewed_or_confirmed(client, seeded_db, monkeypatch):
    monkeypatch.setattr("app.services.ai_pause.now_ist",
                        lambda: datetime(2026, 12, 11, 10, 0, tzinfo=BUSINESS_TIMEZONE))
    _mock_gemini_response(monkeypatch, json.dumps({
        "intent": "pause", "pause_start_date": "2026-12-18", "pause_end_date": "2026-12-18",
    }))
    headers = _login(client, "0000000101", "1234")
    message = "I am travelling from December 15 to December 18."
    before = [seeded_db.scalar(select(func.count(model.id))) for model in (PausePeriod, Message)]
    preview = client.post("/customer/ai-pause/preview", headers=headers, json={"message": message})
    assert preview.status_code == 200
    assert preview.json()["needs_clarification"] is True
    assert preview.json()["can_confirm"] is False
    confirm = client.post("/customer/ai-pause/confirm", headers=headers, json={
        "original_message": message, "intent": "pause",
        "pause_start_date": "2026-12-18", "pause_end_date": "2026-12-18",
    })
    assert confirm.status_code == 400
    assert before == [seeded_db.scalar(select(func.count(model.id))) for model in (PausePeriod, Message)]


def test_provider_503_has_at_most_one_bounded_retry(monkeypatch):
    from fastapi import HTTPException
    from app.services.ai_pause import call_gemini_pause_parser

    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(503, json={"error": {"message": "High demand"}})

    _mock_gemini_transport(monkeypatch, handler)
    with pytest.raises(HTTPException) as raised:
        call_gemini_pause_parser("Pause tomorrow", date(2026, 12, 11))
    assert raised.value.status_code == 503
    assert "retry" in raised.value.detail
    assert len(requests) == 2


@pytest.mark.parametrize("provider_status", [503, 504])
def test_transient_failure_retries_once_then_validates_success(monkeypatch, provider_status):
    from app.services.ai_pause import call_gemini_pause_parser

    attempts = []

    def handler(request):
        attempts.append(time.monotonic())
        if len(attempts) == 1:
            return httpx.Response(provider_status, json={"error": {
                "code": provider_status, "message": "Transient provider failure",
            }})
        return _content_response(json.dumps({
            "intent": "pause", "pause_start_date": "2026-12-15", "pause_end_date": "2026-12-18",
        }))

    _mock_gemini_transport(monkeypatch, handler)
    result = call_gemini_pause_parser("Pause Dec 15 to 18", date(2026, 12, 11))
    assert result.pause_start_date == date(2026, 12, 15)
    assert len(attempts) == 2
    assert attempts[1] - attempts[0] >= 0.5


def test_retry_is_skipped_when_backoff_would_exhaust_deadline(monkeypatch):
    from fastapi import HTTPException
    from app.services.ai_pause import call_gemini_pause_parser

    attempts = []

    def handler(request):
        attempts.append(request)
        return httpx.Response(503, json={"error": {"code": 503, "message": "High demand"}})

    _mock_gemini_transport(monkeypatch, handler)
    monkeypatch.setenv("GEMINI_TIMEOUT_SECONDS", "0.4")
    get_settings.cache_clear()
    with pytest.raises(HTTPException) as exc:
        call_gemini_pause_parser("Pause milk tomorrow", date(2026, 12, 11))
    assert exc.value.status_code == 503
    assert len(attempts) == 1


def test_retry_and_backoff_share_one_cancellable_deadline(monkeypatch, caplog):
    from fastapi import HTTPException
    from app.services.ai_pause import call_gemini_pause_parser

    attempts = []
    cancelled = []

    async def handler(request):
        attempts.append(request.extensions["timeout"]["read"])
        if len(attempts) == 1:
            await asyncio.sleep(0.05)
            return httpx.Response(504, json={"error": {"code": 504, "message": "Temporary timeout"}})
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            cancelled.append(True)
            raise
        raise AssertionError("The request should have been cancelled")

    _mock_gemini_transport(monkeypatch, handler)
    monkeypatch.setenv("GEMINI_TIMEOUT_SECONDS", "1.5")
    get_settings.cache_clear()
    started = time.monotonic()
    with pytest.raises(HTTPException) as exc:
        call_gemini_pause_parser("Pause milk tomorrow", date(2026, 12, 11))
    elapsed = time.monotonic() - started
    assert exc.value.status_code == 503
    assert 1.4 <= elapsed < 2.2
    assert len(attempts) == 2
    assert attempts[1] < attempts[0] - 0.5
    assert cancelled == [True]
    assert "category=timeout" in caplog.text


@pytest.mark.parametrize("clock,accepted", [
    (datetime(2026, 12, 11, 20, 59, tzinfo=BUSINESS_TIMEZONE), True),
    (datetime(2026, 12, 11, 21, 0, tzinfo=BUSINESS_TIMEZONE), True),
    (datetime(2026, 12, 11, 21, 1, tzinfo=BUSINESS_TIMEZONE), False),
    (datetime(2026, 11, 30, 20, 59, tzinfo=BUSINESS_TIMEZONE), True),
    (datetime(2026, 12, 31, 20, 59, tzinfo=BUSINESS_TIMEZONE), True),
    (datetime(2026, 12, 11, 18, 45, tzinfo=timezone.utc), True),
])
def test_tomorrow_preview_uses_one_backend_ist_clock(
    client, seeded_db, monkeypatch, clock, accepted,
):
    local = clock.astimezone(BUSINESS_TIMEZONE)
    tomorrow = local.date() + timedelta(days=1)
    clock_calls = []

    def backend_clock():
        clock_calls.append(True)
        assert len(clock_calls) == 1  # No second clock after the potentially slow AI call.
        return clock

    monkeypatch.setattr("app.services.ai_pause.now_ist", backend_clock)

    def handler(request):
        body = json.loads(request.content)
        assert _request_prompt(body) == "Please stop milk delivery tomorrow."
        assert f"Today's business date in Asia/Kolkata is {local.date()}." in _request_instruction(body)
        assert f"Tomorrow is {tomorrow} in Asia/Kolkata." in _request_instruction(body)
        return _content_response(json.dumps({
            "intent": "pause", "pause_start_date": tomorrow.isoformat(),
            "pause_end_date": tomorrow.isoformat(),
        }))

    _mock_gemini_transport(monkeypatch, handler)
    headers = _login(client, "0000000101", "1234")
    before = [seeded_db.scalar(select(func.count(model.id))) for model in (PausePeriod, Message)]
    response = client.post("/customer/ai-pause/preview", headers=headers,
                           json={"message": "Please stop milk delivery tomorrow."})
    assert response.status_code == 200
    preview = response.json()
    assert preview["pause_start_date"] == preview["pause_end_date"] == tomorrow.isoformat()
    assert preview["can_confirm"] is accepted
    assert preview["evaluated_at_ist"] == local.isoformat()
    assert preview["cutoff_at_ist"] == local.replace(hour=21, minute=0, second=0, microsecond=0).isoformat()
    if accepted:
        assert preview["validation_error"] is None
    else:
        assert "Cutoff passed" in preview["validation_error"]
        assert "2026-12-11 21:00:00 IST" in preview["validation_error"]
        assert "2026-12-11 21:01:00 IST" in preview["validation_error"]
    assert len(clock_calls) == 1
    assert before == [seeded_db.scalar(select(func.count(model.id))) for model in (PausePeriod, Message)]


def test_unambiguous_tomorrow_cannot_use_a_stale_model_date(monkeypatch):
    from app.services.ai_pause import call_gemini_pause_parser

    _mock_gemini_response(monkeypatch, json.dumps({
        "intent": "pause", "pause_start_date": "2026-12-12", "pause_end_date": "2026-12-12",
    }))
    result = call_gemini_pause_parser("Please stop milk delivery tomorrow.", date(2026, 12, 31))
    assert result.pause_start_date == result.pause_end_date == date(2027, 1, 1)


def test_confirmation_rechecks_cutoff_after_allowed_tomorrow_preview(client, seeded_db, monkeypatch):
    clock = [datetime(2026, 12, 11, 20, 59, tzinfo=BUSINESS_TIMEZONE)]
    monkeypatch.setattr("app.services.ai_pause.now_ist", lambda: clock[0])
    _mock_gemini_response(monkeypatch, json.dumps({
        "intent": "pause", "pause_start_date": "2026-12-12", "pause_end_date": "2026-12-12",
    }))
    headers = _login(client, "0000000101", "1234")
    message = "Please stop milk delivery tomorrow."
    preview = client.post("/customer/ai-pause/preview", headers=headers, json={"message": message})
    assert preview.json()["can_confirm"] is True
    before = [seeded_db.scalar(select(func.count(model.id))) for model in (PausePeriod, Message)]
    clock[0] = datetime(2026, 12, 11, 21, 1, tzinfo=BUSINESS_TIMEZONE)
    confirm = client.post("/customer/ai-pause/confirm", headers=headers, json={
        "original_message": message, "intent": "pause",
        "pause_start_date": "2026-12-12", "pause_end_date": "2026-12-12",
    })
    assert confirm.status_code == 400
    assert "Cutoff passed" in confirm.json()["detail"]
    assert before == [seeded_db.scalar(select(func.count(model.id))) for model in (PausePeriod, Message)]


def _login(client, phone: str, pin: str) -> dict[str, str]:
    resp = client.post("/auth/login", json={"phone": phone, "pin": pin})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _mock_gemini_response(monkeypatch, json_text: str):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-gemini-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.8-flash")
    get_settings.cache_clear()

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            pass

        def __init__(self, **_kwargs):
            async def generate_content(**kwargs):
                assert kwargs["config"].response_schema is GeminiPauseExtraction
                return SimpleNamespace(text=json_text)

            self.aio = self
            self.models = SimpleNamespace(generate_content=generate_content)

    monkeypatch.setattr("app.services.ai_pause.genai.Client", FakeClient)


def test_ai_pause_preview_does_not_write_and_confirm_saves_atomically(
    client, seeded_db, monkeypatch
):
    monkeypatch.setattr(
        "app.services.ai_pause.now_ist",
        lambda: datetime(2026, 12, 11, 10, 0, tzinfo=BUSINESS_TIMEZONE),
    )
    monkeypatch.setattr(
        "app.services.pauses.now_ist",
        lambda: datetime(2026, 12, 11, 10, 0, tzinfo=BUSINESS_TIMEZONE),
    )
    _mock_gemini_response(
        monkeypatch,
        '{"intent": "pause", "pause_start_date": "2026-12-15", '
        '"pause_end_date": "2026-12-18", "is_indefinite_pause": false, '
        '"resume_date": null, "needs_clarification": false, "clarification_question": null}',
    )

    sharma = seeded_db.scalar(select(Household).where(Household.household_name == "Sharma"))
    headers = _login(client, "0000000101", "1234")

    # 1. Preview returns valid dates without modifying DB
    preview_resp = client.post(
        "/customer/ai-pause/preview",
        json={"message": "I am travelling from December 15 to December 18."},
        headers=headers,
    )
    assert preview_resp.status_code == 200
    preview = preview_resp.json()
    assert preview["can_confirm"] is True
    assert preview["intent"] == "pause"
    assert preview["pause_start_date"] == "2026-12-15"
    assert preview["pause_end_date"] == "2026-12-18"
    assert (
        seeded_db.scalar(
            select(func.count(PausePeriod.id)).where(PausePeriod.household_id == sharma.id)
        )
        == 0
    )

    # 2. Confirm saves pause and links message_id atomically
    confirm_payload = {
        "original_message": "I am travelling from December 15 to December 18.",
        "intent": "pause",
        "pause_start_date": "2026-12-15",
        "pause_end_date": "2026-12-18",
        "is_indefinite_pause": False,
    }
    confirm_resp = client.post("/customer/ai-pause/confirm", json=confirm_payload, headers=headers)
    assert confirm_resp.status_code == 201
    created = confirm_resp.json()
    assert created["pause"]["start_date"] == "2026-12-15"
    assert created["pause"]["end_date"] == "2026-12-18"
    assert created["message_id"] is not None

    saved_pause = seeded_db.get(PausePeriod, UUID(created["pause"]["id"]))
    assert str(saved_pause.message_id) == created["message_id"]

    # 3. Repeated confirm is rejected with 409 and does not create duplicate pause or orphan message
    msg_count_before = seeded_db.scalar(
        select(func.count(Message.id)).where(Message.household_id == sharma.id)
    )
    dup_resp = client.post("/customer/ai-pause/confirm", json=confirm_payload, headers=headers)
    assert dup_resp.status_code == 409
    assert (
        seeded_db.scalar(
            select(func.count(Message.id)).where(Message.household_id == sharma.id)
        )
        == msg_count_before
    )


def test_ai_resume_preserves_original_pause_message_id_and_blocks_repeat(
    client, seeded_db, monkeypatch
):
    monkeypatch.setattr(
        "app.services.ai_pause.now_ist",
        lambda: datetime(2026, 12, 11, 10, 0, tzinfo=BUSINESS_TIMEZONE),
    )
    monkeypatch.setattr(
        "app.services.pauses.now_ist",
        lambda: datetime(2026, 12, 11, 10, 0, tzinfo=BUSINESS_TIMEZONE),
    )

    sharma = seeded_db.scalar(select(Household).where(Household.household_name == "Sharma"))
    headers = _login(client, "0000000101", "1234")

    # Create initial pause with AI
    _mock_gemini_response(
        monkeypatch,
        '{"intent": "pause", "pause_start_date": "2026-12-15", '
        '"pause_end_date": "2026-12-20", "is_indefinite_pause": false, '
        '"resume_date": null, "needs_clarification": false, "clarification_question": null}',
    )
    p_resp = client.post(
        "/customer/ai-pause/confirm",
        json={
            "original_message": "Pause Dec 15 to 20",
            "intent": "pause",
            "pause_start_date": "2026-12-15",
            "pause_end_date": "2026-12-20",
            "is_indefinite_pause": False,
        },
        headers=headers,
    )
    assert p_resp.status_code == 201
    original_msg_id = p_resp.json()["message_id"]
    pause_id = p_resp.json()["pause"]["id"]

    # Now resume from Dec 18 via AI
    _mock_gemini_response(
        monkeypatch,
        '{"intent": "resume", "pause_start_date": null, "pause_end_date": null, '
        '"is_indefinite_pause": false, "resume_date": "2026-12-18", '
        '"needs_clarification": false, "clarification_question": null}',
    )
    preview_resume = client.post(
        "/customer/ai-pause/preview",
        json={"message": "Resume my milk from December 18."},
        headers=headers,
    )
    assert preview_resume.status_code == 200
    assert preview_resume.json()["can_confirm"] is True
    assert preview_resume.json()["resume_date"] == "2026-12-18"

    confirm_resume = client.post(
        "/customer/ai-pause/confirm",
        json={
            "original_message": "Resume my milk from December 18.",
            "intent": "resume",
            "resume_date": "2026-12-18",
        },
        headers=headers,
    )
    assert confirm_resume.status_code == 201
    assert confirm_resume.json()["pause"]["end_date"] == "2026-12-17"

    # Original pause.message_id must NOT be overwritten
    pause_row = seeded_db.get(PausePeriod, UUID(pause_id))
    assert str(pause_row.message_id) == original_msg_id

    # Repeat resume confirm blocked cleanly
    repeat_resume = client.post(
        "/customer/ai-pause/confirm",
        json={
            "original_message": "Resume my milk from December 18.",
            "intent": "resume",
            "resume_date": "2026-12-18",
        },
        headers=headers,
    )
    assert repeat_resume.status_code == 409


def test_ai_ambiguous_and_absent_end_date_require_clarification(client, seeded_db, monkeypatch):
    monkeypatch.setattr(
        "app.services.ai_pause.now_ist",
        lambda: datetime(2026, 12, 11, 10, 0, tzinfo=BUSINESS_TIMEZONE),
    )
    headers = _login(client, "0000000101", "1234")

    # 1. Unclear request
    _mock_gemini_response(
        monkeypatch,
        '{"intent": "unclear", "pause_start_date": null, "pause_end_date": null, '
        '"is_indefinite_pause": false, "resume_date": null, '
        '"needs_clarification": true, "clarification_question": "Which dates do you want to pause?"}',
    )
    unclear = client.post(
        "/customer/ai-pause/preview",
        json={"message": "Stop milk next week sometime"},
        headers=headers,
    )
    assert unclear.status_code == 200
    assert unclear.json()["can_confirm"] is False
    assert unclear.json()["needs_clarification"] is True

    # 2. Absent end_date without is_indefinite_pause=true must NOT become indefinite
    _mock_gemini_response(
        monkeypatch,
        '{"intent": "pause", "pause_start_date": "2026-12-15", "pause_end_date": null, '
        '"is_indefinite_pause": false, "resume_date": null, '
        '"needs_clarification": false, "clarification_question": null}',
    )
    absent_end = client.post(
        "/customer/ai-pause/preview",
        json={"message": "Pause from December 15"},
        headers=headers,
    )
    assert absent_end.status_code == 200
    assert absent_end.json()["can_confirm"] is False
    assert absent_end.json()["needs_clarification"] is True


def test_ai_cannot_bypass_past_date_or_9pm_cutoff_rules(client, seeded_db, monkeypatch):
    # Current time: Dec 11 21:05 IST -> past 9 PM cutoff for Dec 12!
    monkeypatch.setattr(
        "app.services.ai_pause.now_ist",
        lambda: datetime(2026, 12, 11, 21, 5, tzinfo=BUSINESS_TIMEZONE),
    )
    monkeypatch.setattr(
        "app.services.pauses.now_ist",
        lambda: datetime(2026, 12, 11, 21, 5, tzinfo=BUSINESS_TIMEZONE),
    )
    headers = _login(client, "0000000101", "1234")

    # Past date from Gemini
    _mock_gemini_response(
        monkeypatch,
        '{"intent": "pause", "pause_start_date": "2026-12-10", "pause_end_date": "2026-12-12", '
        '"is_indefinite_pause": false, "resume_date": null, '
        '"needs_clarification": false, "clarification_question": null}',
    )
    past_preview = client.post(
        "/customer/ai-pause/preview",
        json={"message": "Pause Dec 10 to Dec 12"},
        headers=headers,
    )
    assert past_preview.status_code == 200
    assert past_preview.json()["can_confirm"] is False
    assert "past" in past_preview.json()["validation_error"].lower()

    # Cutoff violation for Dec 12 after 9 PM Dec 11
    _mock_gemini_response(
        monkeypatch,
        '{"intent": "pause", "pause_start_date": "2026-12-12", "pause_end_date": "2026-12-12", '
        '"is_indefinite_pause": false, "resume_date": null, '
        '"needs_clarification": false, "clarification_question": null}',
    )
    cutoff_preview = client.post(
        "/customer/ai-pause/preview",
        json={"message": "Stop milk tomorrow"},
        headers=headers,
    )
    assert cutoff_preview.status_code == 200
    assert cutoff_preview.json()["can_confirm"] is False
    assert "9:00 pm" in cutoff_preview.json()["validation_error"].lower()

    # Direct confirm attempt cannot bypass cutoff either
    confirm_bypass = client.post(
        "/customer/ai-pause/confirm",
        json={
            "original_message": "Stop milk tomorrow",
            "intent": "pause",
            "pause_start_date": "2026-12-12",
            "pause_end_date": "2026-12-12",
            "is_indefinite_pause": False,
        },
        headers=headers,
    )
    assert confirm_bypass.status_code == 400


def test_ai_invalid_json_or_missing_key_falls_back_and_manual_pause_works(
    client, seeded_db, monkeypatch
):
    monkeypatch.setattr(
        "app.services.ai_pause.now_ist",
        lambda: datetime(2026, 12, 11, 10, 0, tzinfo=BUSINESS_TIMEZONE),
    )
    monkeypatch.setattr(
        "app.services.pauses.now_ist",
        lambda: datetime(2026, 12, 11, 10, 0, tzinfo=BUSINESS_TIMEZONE),
    )
    headers = _login(client, "0000000101", "1234")

    # 1. Missing GEMINI_API_KEY -> clean 503 without leaking secrets
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()
    no_key = client.post(
        "/customer/ai-pause/preview",
        json={"message": "Stop milk tomorrow"},
        headers=headers,
    )
    assert no_key.status_code == 503

    # 2. Invalid JSON from model -> clean 502
    _mock_gemini_response(monkeypatch, "NOT VALID JSON")
    bad_json = client.post(
        "/customer/ai-pause/preview",
        json={"message": "Stop milk tomorrow"},
        headers=headers,
    )
    assert bad_json.status_code == 502

    # 3. Manual pause still works normally when Gemini is unavailable
    manual = client.post(
        "/customer/pauses",
        json={"start_date": "2026-12-16", "end_date": "2026-12-17"},
        headers=headers,
    )
    assert manual.status_code == 201
    assert manual.json()["start_date"] == "2026-12-16"


def test_owner_whatsapp_assistant_preview_and_confirm(client, seeded_db, monkeypatch):
    monkeypatch.setattr(
        "app.services.ai_pause.now_ist",
        lambda: datetime(2026, 12, 11, 10, 0, tzinfo=BUSINESS_TIMEZONE),
    )
    monkeypatch.setattr(
        "app.services.pauses.now_ist",
        lambda: datetime(2026, 12, 11, 10, 0, tzinfo=BUSINESS_TIMEZONE),
    )
    _mock_gemini_response(
        monkeypatch,
        '{"intent": "pause", "pause_start_date": "2026-12-19", '
        '"pause_end_date": "2026-12-21", "is_indefinite_pause": false, '
        '"resume_date": null, "needs_clarification": false, "clarification_question": null}',
    )

    rao = seeded_db.scalar(select(Household).where(Household.household_name == "Rao"))
    owner_headers = _login(client, "0000000901", "9999")

    preview = client.post(
        "/owner/ai-whatsapp/preview",
        json={
            "household_id": str(rao.id),
            "message": "Hi, please stop milk from Dec 19 to Dec 21",
        },
        headers=owner_headers,
    )
    assert preview.status_code == 200
    assert preview.json()["can_confirm"] is True
    assert preview.json()["pause_start_date"] == "2026-12-19"
    assert (
        seeded_db.scalar(
            select(func.count(PausePeriod.id)).where(PausePeriod.household_id == rao.id)
        )
        == 0
    )

    confirm = client.post(
        "/owner/ai-whatsapp/confirm",
        json={
            "household_id": str(rao.id),
            "original_message": "Hi, please stop milk from Dec 19 to Dec 21",
            "intent": "pause",
            "pause_start_date": "2026-12-19",
            "pause_end_date": "2026-12-21",
            "is_indefinite_pause": False,
        },
        headers=owner_headers,
    )
    assert confirm.status_code == 201
    assert confirm.json()["pause"]["household_id"] == str(rao.id)
