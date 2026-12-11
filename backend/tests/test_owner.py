"""Owner dashboard, tomorrow requirement, corrections, audit history, and message tests."""

from datetime import date

from sqlalchemy import select

from app.models import Delivery, DeliveryCorrection, Household, User


def _login(client, phone: str, pin: str) -> dict[str, str]:
    resp = client.post("/auth/login", json={"phone": phone, "pin": pin})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_owner_tomorrow_milk_requirement_excludes_paused_and_inactive(client, seeded_db, monkeypatch):
    monkeypatch.setattr("app.routers.owner.today_ist", lambda: date(2026, 12, 11))

    # Deactivate Thomas (500 ml)
    thomas = seeded_db.scalar(select(Household).where(Household.household_name == "Thomas"))
    thomas.is_active = False
    seeded_db.commit()

    owner_headers = _login(client, "0000000901", "9999")
    resp = client.get("/owner/dashboard?month=2026-11", headers=owner_headers)
    assert resp.status_code == 200
    data = resp.json()

    # Tomorrow is Dec 12: Khan (1000 ml) is paused Dec 10-12, Thomas (500 ml) is inactive.
    # Total seeded daily ml = 9500 - 1000 - 500 = 8000 ml across 6 households.
    assert data["active_household_count"] == 7
    assert data["total_monthly_bill_paise"] == 1_534_400
    assert data["tomorrow_ist"] == "2026-12-12"
    assert data["tomorrow_total_ml"] == 8000
    assert data["tomorrow_household_count"] == 6

    # Individual household view for Khan in Nov 2026
    khan = seeded_db.scalar(select(Household).where(Household.household_name == "Khan"))
    detail_resp = client.get(f"/owner/households/{khan.id}?month=2026-11", headers=owner_headers)
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["monthly_bill"]["total_amount_paise"] == 140_000
    assert detail["monthly_bill"]["delivered_days"] == 25
    assert detail["monthly_bill"]["paused_days"] == 5
    assert len(detail["history"]) == 30


def test_owner_resolve_unmarked_and_correct_existing_preserves_audit_and_recalculates_bill(
    client, seeded_db, monkeypatch
):
    monkeypatch.setattr("app.routers.owner.today_ist", lambda: date(2026, 12, 11))
    owner_headers = _login(client, "0000000901", "9999")
    owner_user = seeded_db.scalar(select(User).where(User.role == "owner"))
    sharma = seeded_db.scalar(select(Household).where(Household.household_name == "Sharma"))

    # Delete Sharma's Dec 8 delivery row to create a past unmarked date
    dec8_row = seeded_db.scalar(
        select(Delivery).where(
            Delivery.household_id == sharma.id,
            Delivery.delivery_date == date(2026, 12, 8),
        )
    )
    seeded_db.delete(dec8_row)
    seeded_db.commit()

    unmarked_resp = client.get("/owner/unmarked", headers=owner_headers)
    assert unmarked_resp.status_code == 200
    assert any(
        item["household_name"] == "Sharma" and item["delivery_date"] == "2026-12-08"
        for item in unmarked_resp.json()
    )

    # Resolve unmarked Dec 8 -> delivered (marked_by must be owner_user.id)
    resolve_resp = client.post(
        "/owner/deliveries/correct",
        json={
            "household_id": str(sharma.id),
            "delivery_date": "2026-12-08",
            "corrected_status": "delivered",
            "correction_reason": "Confirmed delivery with staff notebook",
        },
        headers=owner_headers,
    )
    assert resolve_resp.status_code == 200
    resolved = resolve_resp.json()
    assert resolved["delivery"]["marked_by"] == str(owner_user.id)
    assert resolved["correction"]["original_status"] == "unmarked"
    assert resolved["correction"]["corrected_status"] == "delivered"

    # Now correct Dec 8 -> not_delivered and check bill updates dynamically
    correct_resp = client.post(
        "/owner/deliveries/correct",
        json={
            "household_id": str(sharma.id),
            "delivery_date": "2026-12-08",
            "corrected_status": "not_delivered",
            "correction_reason": "Customer confirmed milk was skipped",
            "not_delivered_reason": "Gate locked",
        },
        headers=owner_headers,
    )
    assert correct_resp.status_code == 200
    assert correct_resp.json()["correction"]["original_status"] == "delivered"

    # Both audit entries are preserved
    audit_resp = client.get("/owner/corrections", headers=owner_headers)
    assert audit_resp.status_code == 200
    assert len(audit_resp.json()) == 2

    # Check Sharma's Dec 2026 bill: 9 delivered days (Dec 1-7, 9, 10) * 5600 = 50400 paise
    bills_resp = client.get("/owner/households?month=2026-12", headers=owner_headers)
    assert bills_resp.status_code == 200
    sharma_entry = next(
        row for row in bills_resp.json() if row["household"]["household_name"] == "Sharma"
    )
    assert sharma_entry["monthly_bill"]["delivered_days"] == 9
    assert sharma_entry["monthly_bill"]["not_delivered_days"] == 1
    assert sharma_entry["monthly_bill"]["total_amount_paise"] == 50400


def test_owner_views_and_resolves_customer_messages(client, seeded_db, monkeypatch):
    monkeypatch.setattr("app.routers.customer.today_ist", lambda: date(2026, 12, 11))
    sharma_headers = _login(client, "0000000101", "1234")
    owner_headers = _login(client, "0000000901", "9999")

    create_msg = client.post(
        "/customer/messages",
        json={
            "message": "Packet leaked today",
            "message_type": "complaint",
            "delivery_date": "2026-12-10",
        },
        headers=sharma_headers,
    )
    assert create_msg.status_code == 201
    msg_id = create_msg.json()["id"]

    owner_msgs = client.get("/owner/messages", headers=owner_headers)
    assert owner_msgs.status_code == 200
    assert len(owner_msgs.json()) == 1
    assert owner_msgs.json()[0]["delivery_date"] == "2026-12-10"

    review_resp = client.patch(
        f"/owner/messages/{msg_id}",
        json={"status": "under_review"},
        headers=owner_headers,
    )
    assert review_resp.status_code == 200
    assert review_resp.json()["status"] == "under_review"

    patch_resp = client.patch(
        f"/owner/messages/{msg_id}",
        json={"status": "resolved"},
        headers=owner_headers,
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["status"] == "resolved"
