"""Role-based access control, DB-role trust, and household isolation tests."""

from datetime import date

import jwt
from sqlalchemy import select

from app.config import get_settings
from app.models import Delivery, Household, PausePeriod, User


def _login(client, phone: str, pin: str) -> dict[str, str]:
    resp = client.post("/auth/login", json={"phone": phone, "pin": pin})
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_role_enforcement_blocks_cross_role_access(client, seeded_db):
    customer_headers = _login(client, "0000000101", "1234")
    staff_headers = _login(client, "0000000201", "2345")
    owner_headers = _login(client, "0000000901", "9999")

    # Unauthenticated
    assert client.get("/customer/dashboard").status_code == 401
    assert client.get("/staff/deliveries").status_code == 401
    assert client.get("/owner/dashboard").status_code == 401

    # Customer cannot access staff or owner endpoints
    assert client.get("/staff/deliveries", headers=customer_headers).status_code == 403
    assert client.get("/owner/dashboard", headers=customer_headers).status_code == 403

    # Staff cannot access customer or owner endpoints
    assert client.get("/customer/dashboard", headers=staff_headers).status_code == 403
    assert client.get("/owner/dashboard", headers=staff_headers).status_code == 403

    # Owner cannot access customer or staff endpoints
    assert client.get("/customer/dashboard", headers=owner_headers).status_code == 403
    assert client.get("/staff/deliveries", headers=owner_headers).status_code == 403


def test_authorization_uses_database_role_not_jwt_role_claim(client, seeded_db):
    customer = seeded_db.scalar(select(User).where(User.phone == "0000000101"))
    settings = get_settings()

    # Craft a validly signed JWT containing a spoofed role="owner" claim for a household user.
    spoofed_token = jwt.encode(
        {
            "sub": str(customer.id),
            "role": "owner",
            "exp": 4102444800,
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    headers = {"Authorization": f"Bearer {spoofed_token}"}

    # DB role is still 'household', so owner route must reject with 403
    assert client.get("/owner/dashboard", headers=headers).status_code == 403
    assert client.get("/customer/dashboard", headers=headers).status_code == 200


def test_customer_cannot_access_or_modify_other_household_resources(client, seeded_db):
    sharma_headers = _login(client, "0000000101", "1234")
    khan = seeded_db.scalar(select(Household).where(Household.household_name == "Khan"))
    khan_pause = seeded_db.scalar(
        select(PausePeriod).where(
            PausePeriod.household_id == khan.id,
            PausePeriod.start_date == date(2026, 12, 10),
        )
    )
    khan_delivery = seeded_db.scalar(
        select(Delivery).where(Delivery.household_id == khan.id)
    )

    # Sharma cannot resume Khan's pause
    resume_resp = client.post(
        f"/customer/pauses/{khan_pause.id}/resume",
        json={"resume_date": "2026-12-20"},
        headers=sharma_headers,
    )
    assert resume_resp.status_code == 403

    # Sharma cannot report a missed delivery referencing Khan's delivery_id
    msg_resp = client.post(
        "/customer/messages",
        json={
            "message": "Trying another household delivery",
            "message_type": "missed_delivery",
            "delivery_date": khan_delivery.delivery_date.isoformat(),
            "delivery_id": str(khan_delivery.id),
        },
        headers=sharma_headers,
    )
    assert msg_resp.status_code == 403
