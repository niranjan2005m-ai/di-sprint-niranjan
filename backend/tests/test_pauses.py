"""Pause creation, overlap, 9 PM Asia/Kolkata cutoff, and resume rule tests."""

from datetime import date, datetime, timezone

import pytest

from app.config import BUSINESS_TIMEZONE
from app.models import Household
from app.services.pauses import create_pause_period, resume_pause_period, validate_cutoff_for_date
from sqlalchemy import select


def _login(client, phone: str, pin: str) -> dict[str, str]:
    resp = client.post("/auth/login", json={"phone": phone, "pin": pin})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.mark.parametrize("hour,minute,second,microsecond,accepted", [
    (20, 59, 0, 0, True), (21, 0, 0, 0, True),
    (21, 0, 0, 1, False), (21, 1, 0, 0, False),
])
def test_december_12_cutoff_uses_ist_inclusively(hour, minute, second, microsecond, accepted):
    from fastapi import HTTPException

    local = datetime(2026, 12, 11, hour, minute, second, microsecond, tzinfo=BUSINESS_TIMEZONE)
    for clock in (local, local.astimezone(timezone.utc)):
        if accepted:
            validate_cutoff_for_date(date(2026, 12, 12), clock)
        else:
            with pytest.raises(HTTPException) as exc:
                validate_cutoff_for_date(date(2026, 12, 12), clock)
            assert "2026-12-11 21:00:00 IST" in exc.value.detail
            if microsecond:
                assert "checked at 2026-12-11 21:00:00.000001 IST" in exc.value.detail


def test_cutoff_normalizes_date_before_checking_past_dates():
    from fastapi import HTTPException

    # Dec 11 in UTC is already Dec 12 in IST. Dec 11 is a past business date.
    with pytest.raises(HTTPException) as exc:
        validate_cutoff_for_date(date(2026, 12, 11), datetime(2026, 12, 11, 19, tzinfo=timezone.utc))
    assert "past dates" in exc.value.detail


def test_cutoff_rejects_naive_internal_clock():
    with pytest.raises(ValueError, match="timezone-aware"):
        validate_cutoff_for_date(date(2026, 12, 12), datetime(2026, 12, 11, 20, 59))


def test_pause_cutoff_9pm_ist_boundary(seeded_db):
    from app.models import User

    sharma = seeded_db.scalar(select(Household).where(Household.household_name == "Sharma"))
    sharma_user = seeded_db.scalar(select(User).where(User.phone == "0000000101"))

    # Exactly 21:00:00 IST on Dec 14 for Dec 15 pause -> allowed
    at_cutoff = datetime(2026, 12, 14, 21, 0, 0, tzinfo=BUSINESS_TIMEZONE)
    pause = create_pause_period(
        db=seeded_db,
        household=sharma,
        actor=sharma_user,
        start_date=date(2026, 12, 15),
        end_date=date(2026, 12, 17),
        current_ist=at_cutoff,
    )
    assert pause.start_date == date(2026, 12, 15)

    # 21:00:01 IST on Dec 19 for Dec 20 pause -> rejected
    from fastapi import HTTPException

    after_cutoff = datetime(2026, 12, 19, 21, 0, 1, tzinfo=BUSINESS_TIMEZONE)
    with pytest.raises(HTTPException) as exc:
        create_pause_period(
            db=seeded_db,
            household=sharma,
            actor=sharma_user,
            start_date=date(2026, 12, 20),
            end_date=date(2026, 12, 21),
            current_ist=after_cutoff,
        )
    assert exc.value.status_code == 400


def test_pause_overlap_and_past_date_rejected(client, seeded_db, monkeypatch):
    monkeypatch.setattr(
        "app.services.pauses.now_ist",
        lambda: datetime(2026, 12, 11, 13, 0, tzinfo=BUSINESS_TIMEZONE),
    )
    headers = _login(client, "0000000101", "1234")

    # Past date rejected
    past_resp = client.post(
        "/customer/pauses",
        json={"start_date": "2026-12-10", "end_date": "2026-12-11"},
        headers=headers,
    )
    assert past_resp.status_code == 400

    # Valid pause Dec 15..18
    ok_resp = client.post(
        "/customer/pauses",
        json={"start_date": "2026-12-15", "end_date": "2026-12-18"},
        headers=headers,
    )
    assert ok_resp.status_code == 201

    # Overlapping pause Dec 17..20 rejected with 409
    overlap_resp = client.post(
        "/customer/pauses",
        json={"start_date": "2026-12-17", "end_date": "2026-12-20"},
        headers=headers,
    )
    assert overlap_resp.status_code == 409


def test_all_four_resume_rules(seeded_db):
    from app.models import User

    sharma = seeded_db.scalar(select(Household).where(Household.household_name == "Sharma"))
    sharma_user = seeded_db.scalar(select(User).where(User.phone == "0000000101"))
    early_now = datetime(2026, 12, 11, 10, 0, tzinfo=BUSINESS_TIMEZONE)

    # 1. R <= start_date -> cancelled_at set
    p1 = create_pause_period(seeded_db, sharma, sharma_user, date(2026, 12, 15), date(2026, 12, 18), early_now)
    resumed_p1 = resume_pause_period(seeded_db, p1, date(2026, 12, 15), early_now)
    assert resumed_p1.cancelled_at is not None

    # 2. start_date < R <= end_date -> end_date = R - 1 day
    p2 = create_pause_period(seeded_db, sharma, sharma_user, date(2026, 12, 20), date(2026, 12, 25), early_now)
    resumed_p2 = resume_pause_period(seeded_db, p2, date(2026, 12, 22), early_now)
    assert resumed_p2.cancelled_at is None
    assert resumed_p2.end_date == date(2026, 12, 21)

    # 3. end_date is None (ongoing pause) -> end_date = R - 1 day
    p3 = create_pause_period(seeded_db, sharma, sharma_user, date(2026, 12, 26), None, early_now)
    resumed_p3 = resume_pause_period(seeded_db, p3, date(2026, 12, 28), early_now)
    assert resumed_p3.end_date == date(2026, 12, 27)

    # 4. R > end_date -> unchanged, never extended
    resumed_p2_again = resume_pause_period(seeded_db, resumed_p2, date(2026, 12, 24), early_now)
    assert resumed_p2_again.end_date == date(2026, 12, 21)
