"""Tests for staff route restriction, derived statuses, duplicate protection, and missed delivery messages."""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models import Delivery, Household, Message
from app.services.status import derive_delivery_status
from migrate_phase2 import migrate_phase2


def _login(client, phone: str, pin: str) -> dict[str, str]:
    resp = client.post("/auth/login", json={"phone": phone, "pin": pin})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_staff_route_today_only_excludes_paused_and_inactive(client, seeded_db, monkeypatch):
    monkeypatch.setattr("app.routers.staff.today_ist", lambda: date(2026, 12, 11))

    # Deactivate Bhat household; Bhat must be excluded from staff route while keeping historical rows
    bhat = seeded_db.scalar(select(Household).where(Household.household_name == "Bhat"))
    bhat.is_active = False
    seeded_db.commit()

    staff_headers = _login(client, "0000000201", "2345")

    # Even if a client passes a date query parameter, staff endpoint ignores it and returns today's route
    resp = client.get("/staff/deliveries?delivery_date=2026-11-01", headers=staff_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["delivery_date"] == "2026-12-11"

    names = {item["household_name"] for item in data["items"]}
    # Khan is paused Dec 10-12; Bhat is inactive -> 6 active households remain
    assert "Khan" not in names
    assert "Bhat" not in names
    assert len(names) == 6
    assert all(item["status"] == "pending" for item in data["items"])

    # Bhat historical deliveries remain preserved
    bhat_hist_count = seeded_db.scalar(
        select(func.count(Delivery.id)).where(Delivery.household_id == bhat.id)
    )
    assert bhat_hist_count > 0


def test_staff_mark_delivery_duplicate_and_concurrent_protection(client, seeded_db, monkeypatch):
    monkeypatch.setattr("app.routers.staff.today_ist", lambda: date(2026, 12, 11))
    staff_headers = _login(client, "0000000201", "2345")
    sharma = seeded_db.scalar(select(Household).where(Household.household_name == "Sharma"))

    # not_delivered without reason fails validation
    bad_resp = client.post(
        "/staff/deliveries",
        json={"household_id": str(sharma.id), "status": "not_delivered", "not_delivered_reason": "  "},
        headers=staff_headers,
    )
    assert bad_resp.status_code == 400

    # First mark succeeds
    first = client.post(
        "/staff/deliveries",
        json={"household_id": str(sharma.id), "status": "delivered"},
        headers=staff_headers,
    )
    assert first.status_code == 201
    assert first.json()["price_per_litre_paise"] == 5600

    # Repeated attempt blocked with 409 Conflict
    second = client.post(
        "/staff/deliveries",
        json={"household_id": str(sharma.id), "status": "delivered"},
        headers=staff_headers,
    )
    assert second.status_code == 409

    # Simulated concurrent race: commit raises IntegrityError -> handled cleanly as 409 Conflict
    rao = seeded_db.scalar(select(Household).where(Household.household_name == "Rao"))
    original_commit = seeded_db.commit

    def _raise_integrity_once():
        raise IntegrityError("INSERT INTO deliveries ...", {}, Exception("UNIQUE constraint failed"))

    monkeypatch.setattr(seeded_db, "commit", _raise_integrity_once)
    race_resp = client.post(
        "/staff/deliveries",
        json={"household_id": str(rao.id), "status": "delivered"},
        headers=staff_headers,
    )
    monkeypatch.setattr(seeded_db, "commit", original_commit)
    assert race_resp.status_code == 409

    # Exactly 1 delivery row exists for Sharma on Dec 11 and 0 for Rao on Dec 11
    sharma_count = seeded_db.scalar(
        select(func.count(Delivery.id)).where(
            Delivery.household_id == sharma.id,
            Delivery.delivery_date == date(2026, 12, 11),
        )
    )
    rao_count = seeded_db.scalar(
        select(func.count(Delivery.id)).where(
            Delivery.household_id == rao.id,
            Delivery.delivery_date == date(2026, 12, 11),
        )
    )
    assert sharma_count == 1
    assert rao_count == 0


def test_customer_missed_delivery_report_without_delivery_row(client, seeded_db, monkeypatch):
    monkeypatch.setattr("app.routers.customer.today_ist", lambda: date(2026, 12, 11))
    sharma_headers = _login(client, "0000000101", "1234")
    sharma = seeded_db.scalar(select(Household).where(Household.household_name == "Sharma"))

    # No delivery row exists for Sharma on 2026-12-11 yet
    resp = client.post(
        "/customer/messages",
        json={
            "message": "Milk was not delivered this morning",
            "message_type": "missed_delivery",
            "delivery_date": "2026-12-11",
        },
        headers=sharma_headers,
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["household_id"] == str(sharma.id)
    assert data["delivery_id"] is None
    assert data["delivery_date"] == "2026-12-11"
    assert data["status"] == "open"

    # Cannot report future missed delivery
    future_resp = client.post(
        "/customer/messages",
        json={
            "message": "Future report",
            "message_type": "missed_delivery",
            "delivery_date": "2026-12-12",
        },
        headers=sharma_headers,
    )
    assert future_resp.status_code == 400


def test_derived_statuses_strict_six_values_and_migration_idempotent(db_session, seeded_db):
    # Migration is idempotent on existing schema
    migrate_phase2(db_session.get_bind())

    sharma = seeded_db.scalar(select(Household).where(Household.household_name == "Sharma"))
    assert derive_delivery_status(date(2026, 10, 31), sharma, None, [], date(2026, 12, 11)) == "not_subscribed"
    assert derive_delivery_status(date(2026, 12, 11), sharma, None, [], date(2026, 12, 11)) == "pending"
    assert derive_delivery_status(date(2026, 12, 12), sharma, None, [], date(2026, 12, 11)) is None

    # Inactive household: never pending or unmarked, never emits unofficial status
    sharma.is_active = False
    assert derive_delivery_status(date(2026, 12, 11), sharma, None, [], date(2026, 12, 11)) is None
    assert derive_delivery_status(date(2026, 12, 12), sharma, None, [], date(2026, 12, 11)) is None
