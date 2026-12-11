"""Database model, constraint, and integer billing calculation tests."""

from datetime import date

import pytest
from sqlalchemy.exc import IntegrityError

from app.config import MILK_PRICE_PER_LITRE_PAISE
from app.models import Delivery, DeliveryCorrection, Household, Message, PausePeriod, User
from app.services.billing import calculate_billed_total_paise, calculate_delivery_amount_paise
from app.services.security import hash_pin


def _create_household_and_users(db_session):
    household = Household(
        household_name="Test Sharma",
        address="10 Main Road, Vijayanagar, Mysuru",
        landmark="Near Park",
        daily_quantity_ml=1000,
        start_date=date(2026, 11, 1),
        is_active=True,
    )
    db_session.add(household)
    db_session.flush()

    customer = User(
        name="Customer",
        phone="0000000301",
        pin_hash=hash_pin("1234"),
        role="household",
        household_id=household.id,
    )
    staff = User(
        name="Staff",
        phone="0000000302",
        pin_hash=hash_pin("2345"),
        role="staff",
        household_id=None,
    )
    owner = User(
        name="Owner",
        phone="0000000303",
        pin_hash=hash_pin("9999"),
        role="owner",
        household_id=None,
    )
    db_session.add_all([customer, staff, owner])
    db_session.commit()
    return household, customer, staff, owner


def test_all_six_models_create_and_link(db_session):
    household, customer, staff, owner = _create_household_and_users(db_session)

    delivery = Delivery(
        household_id=household.id,
        delivery_date=date(2026, 11, 1),
        quantity_ml=1000,
        price_per_litre_paise=MILK_PRICE_PER_LITRE_PAISE,
        status="delivered",
        marked_by=staff.id,
    )
    db_session.add(delivery)
    db_session.flush()

    message = Message(
        household_id=household.id,
        delivery_id=delivery.id,
        message="Please pause tomorrow",
        message_type="pause_request",
        status="open",
    )
    db_session.add(message)
    db_session.flush()

    pause = PausePeriod(
        household_id=household.id,
        start_date=date(2026, 11, 5),
        end_date=date(2026, 11, 6),
        created_by=customer.id,
        message_id=message.id,
    )
    correction = DeliveryCorrection(
        delivery_id=delivery.id,
        original_status="delivered",
        corrected_status="not_delivered",
        correction_reason="Marked delivered by mistake",
        owner_user_id=owner.id,
    )
    db_session.add_all([pause, correction])
    db_session.commit()

    assert len(household.deliveries) == 1
    assert len(delivery.corrections) == 1
    assert pause.message_id == message.id


def test_household_delivery_uniqueness_constraint(db_session):
    household, _, staff, _ = _create_household_and_users(db_session)

    d1 = Delivery(
        household_id=household.id,
        delivery_date=date(2026, 11, 2),
        quantity_ml=1000,
        price_per_litre_paise=MILK_PRICE_PER_LITRE_PAISE,
        status="delivered",
        marked_by=staff.id,
    )
    d2 = Delivery(
        household_id=household.id,
        delivery_date=date(2026, 11, 2),
        quantity_ml=1000,
        price_per_litre_paise=MILK_PRICE_PER_LITRE_PAISE,
        status="not_delivered",
        marked_by=staff.id,
        not_delivered_reason="Gate locked",
    )
    db_session.add(d1)
    db_session.commit()

    db_session.add(d2)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_not_delivered_requires_nonempty_reason(db_session):
    household, _, staff, _ = _create_household_and_users(db_session)

    missing_reason = Delivery(
        household_id=household.id,
        delivery_date=date(2026, 11, 3),
        quantity_ml=1000,
        price_per_litre_paise=MILK_PRICE_PER_LITRE_PAISE,
        status="not_delivered",
        marked_by=staff.id,
        not_delivered_reason=None,
    )
    db_session.add(missing_reason)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    blank_reason = Delivery(
        household_id=household.id,
        delivery_date=date(2026, 11, 4),
        quantity_ml=1000,
        price_per_litre_paise=MILK_PRICE_PER_LITRE_PAISE,
        status="not_delivered",
        marked_by=staff.id,
        not_delivered_reason="   ",
    )
    db_session.add(blank_reason)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_user_role_household_link_constraints(db_session):
    household, _, _, _ = _create_household_and_users(db_session)

    household_without_link = User(
        name="Broken Household User",
        phone="0000000399",
        pin_hash=hash_pin("1234"),
        role="household",
        household_id=None,
    )
    db_session.add(household_without_link)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    staff_with_link = User(
        name="Broken Staff User",
        phone="0000000398",
        pin_hash=hash_pin("1234"),
        role="staff",
        household_id=household.id,
    )
    db_session.add(staff_with_link)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_integer_billing_calculations_and_half_up_rounding():
    assert calculate_delivery_amount_paise(1000, 5600) == 5600
    assert calculate_delivery_amount_paise(500, 5600) == 2800
    assert calculate_delivery_amount_paise(1500, 5600) == 8400
    # Half-up rounding checks: 100 * 555 / 1000 = 55.5 -> 56; 100 * 554 / 1000 = 55.4 -> 55
    assert calculate_delivery_amount_paise(100, 555) == 56
    assert calculate_delivery_amount_paise(100, 554) == 55

    deliveries = [
        Delivery(quantity_ml=1000, price_per_litre_paise=5600, status="delivered"),
        Delivery(quantity_ml=500, price_per_litre_paise=5600, status="not_delivered"),
    ]
    assert calculate_billed_total_paise(deliveries) == 5600
