"""Mocked Gemini AI Pause Assistant tests covering validation, security, and fallbacks."""

from datetime import date, datetime
from types import SimpleNamespace
from uuid import UUID

from sqlalchemy import func, select

from app.config import BUSINESS_TIMEZONE, get_settings
from app.models import Household, Message, PausePeriod


def _login(client, phone: str, pin: str) -> dict[str, str]:
    resp = client.post("/auth/login", json={"phone": phone, "pin": pin})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _mock_gemini_response(monkeypatch, json_text: str):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-gemini-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.8-flash")
    get_settings.cache_clear()

    class FakeClient:
        def __init__(self, **_kwargs):
            self.interactions = SimpleNamespace(
                create=lambda **_call_kwargs: SimpleNamespace(output_text=json_text)
            )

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
