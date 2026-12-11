"""Seed script accuracy and idempotency tests."""

from datetime import date, datetime, timezone

from sqlalchemy import func, select

from app.models import Delivery, DeliveryCorrection, Household, Message, PausePeriod, User
from app.services.billing import calculate_billed_total_paise
from seed import seed_demo_data


def test_seed_november_and_december_totals(db_session):
    summary = seed_demo_data(db_session, today_ist=date(2026, 12, 11))

    assert summary["created_households"] == 8
    assert summary["created_users"] == 10
    assert summary["created_pauses"] == 3

    all_users = list(db_session.scalars(select(User)))
    assert len(all_users) == 10
    assert sum(1 for u in all_users if u.role == "household" and u.household_id is not None) == 8
    assert sum(1 for u in all_users if u.role == "staff" and u.household_id is None) == 1
    assert sum(1 for u in all_users if u.role == "owner" and u.household_id is None) == 1

    nov_deliveries = list(
        db_session.scalars(
            select(Delivery).where(
                Delivery.delivery_date >= date(2026, 11, 1),
                Delivery.delivery_date <= date(2026, 11, 30),
            )
        )
    )
    total_nov_ml = sum(d.quantity_ml for d in nov_deliveries)
    assert total_nov_ml == 274_000
    assert calculate_billed_total_paise(nov_deliveries) == 1_534_400

    khan = db_session.scalar(select(Household).where(Household.household_name == "Khan"))
    reddy = db_session.scalar(select(Household).where(Household.household_name == "Reddy"))
    assert khan is not None and reddy is not None

    khan_nov = [d for d in nov_deliveries if d.household_id == khan.id]
    reddy_nov = [d for d in nov_deliveries if d.household_id == reddy.id]
    assert calculate_billed_total_paise(khan_nov) == 140_000
    assert calculate_billed_total_paise(reddy_nov) == 302_400

    # December 1..10 (yesterday relative to 2026-12-11), skipping Dec 10 for paused Khan
    dec_khan_dates = set(
        db_session.scalars(
            select(Delivery.delivery_date).where(
                Delivery.household_id == khan.id,
                Delivery.delivery_date >= date(2026, 12, 1),
            )
        )
    )
    assert date(2026, 12, 9) in dec_khan_dates
    assert date(2026, 12, 10) not in dec_khan_dates
    assert date(2026, 12, 11) not in dec_khan_dates


def test_seed_is_rerunnable_and_preserves_user_changes(db_session):
    seed_demo_data(db_session, today_ist=date(2026, 12, 11))

    # Second run creates nothing new
    second = seed_demo_data(db_session, today_ist=date(2026, 12, 11))
    assert second == {
        "created_households": 0,
        "created_users": 0,
        "created_pauses": 0,
        "created_deliveries": 0,
    }
    assert db_session.scalar(select(func.count(User.id))) == 10

    # Simulate user modifications:
    # 1. Cancel Khan's Dec 10 pause
    khan = db_session.scalar(select(Household).where(Household.household_name == "Khan"))
    khan_dec_pause = db_session.scalar(
        select(PausePeriod).where(
            PausePeriod.household_id == khan.id,
            PausePeriod.start_date == date(2026, 12, 10),
        )
    )
    khan_dec_pause.cancelled_at = datetime.now(timezone.utc)

    # 2. Mark Sharma's Nov 1 delivery as not_delivered and add a correction + message
    sharma = db_session.scalar(select(Household).where(Household.household_name == "Sharma"))
    owner = db_session.scalar(select(User).where(User.role == "owner"))
    sharma_nov1 = db_session.scalar(
        select(Delivery).where(
            Delivery.household_id == sharma.id,
            Delivery.delivery_date == date(2026, 11, 1),
        )
    )
    sharma_nov1.status = "not_delivered"
    sharma_nov1.not_delivered_reason = "Customer away"

    db_session.add(
        DeliveryCorrection(
            delivery_id=sharma_nov1.id,
            original_status="delivered",
            corrected_status="not_delivered",
            correction_reason="Owner verified customer request",
            owner_user_id=owner.id,
        )
    )
    db_session.add(
        Message(
            household_id=sharma.id,
            delivery_id=sharma_nov1.id,
            message="Missed delivery report",
            message_type="missed_delivery",
            status="resolved",
        )
    )

    # 3. Deactivate Bhat household before Dec 12 seed
    bhat = db_session.scalar(select(Household).where(Household.household_name == "Bhat"))
    bhat.is_active = False
    db_session.commit()

    # Re-run seed on Dec 12: Dec 11 is now yesterday
    seed_demo_data(db_session, today_ist=date(2026, 12, 12))

    db_session.refresh(sharma_nov1)
    assert sharma_nov1.status == "not_delivered"
    assert sharma_nov1.not_delivered_reason == "Customer away"

    # Cancelled demo pause must NOT be recreated
    khan_dec_pauses = db_session.scalar(
        select(func.count(PausePeriod.id)).where(
            PausePeriod.household_id == khan.id,
            PausePeriod.start_date == date(2026, 12, 10),
        )
    )
    assert khan_dec_pauses == 1

    # Corrections and messages preserved
    assert db_session.scalar(select(func.count(DeliveryCorrection.id))) == 1
    assert db_session.scalar(select(func.count(Message.id))) == 1

    # Inactive Bhat household must NOT receive Dec 11 delivery
    bhat_dec11 = db_session.scalar(
        select(Delivery).where(
            Delivery.household_id == bhat.id,
            Delivery.delivery_date == date(2026, 12, 11),
        )
    )
    assert bhat_dec11 is None
