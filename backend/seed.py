"""Idempotent, rerunnable demo seed script for Gokula MilkFlow."""

from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import BUSINESS_TIMEZONE, MILK_PRICE_PER_LITRE_PAISE
from app.database import get_session_factory
from app.models import Delivery, Household, PausePeriod, User
from app.services.security import hash_pin

DEMO_START_DATE = date(2026, 11, 1)

# Clearly fictional demo-only phone identifiers (0000000xxx cannot match real numbers)
DEMO_HOUSEHOLDS = [
    {
        "household_name": "Sharma",
        "address": "14, 2nd Cross, Vijayanagar 1st Stage, Mysuru",
        "landmark": "Near Water Tank Circle",
        "daily_quantity_ml": 1000,
        "user_name": "Anil Sharma",
        "phone": "0000000101",
        "pin": "1234",
    },
    {
        "household_name": "Rao",
        "address": "28, 5th Main, Vijayanagar 2nd Stage, Mysuru",
        "landmark": "Opposite Ganesha Temple",
        "daily_quantity_ml": 500,
        "user_name": "Meera Rao",
        "phone": "0000000102",
        "pin": "1234",
    },
    {
        "household_name": "Iyer",
        "address": "7, 1st Cross, Vijayanagar 3rd Stage, Mysuru",
        "landmark": "Beside Sankalpa Park",
        "daily_quantity_ml": 2000,
        "user_name": "Suresh Iyer",
        "phone": "0000000103",
        "pin": "1234",
    },
    {
        "household_name": "Khan",
        "address": "42, 8th Main, Vijayanagar 2nd Stage, Mysuru",
        "landmark": "Near High Tension Double Road",
        "daily_quantity_ml": 1000,
        "user_name": "Imran Khan",
        "phone": "0000000104",
        "pin": "1234",
    },
    {
        "household_name": "Gowda",
        "address": "19, 3rd Main, Vijayanagar 4th Stage, Mysuru",
        "landmark": "Near Kaveri School",
        "daily_quantity_ml": 1500,
        "user_name": "Kavitha Gowda",
        "phone": "0000000105",
        "pin": "1234",
    },
    {
        "household_name": "Thomas",
        "address": "63, 4th Cross, Vijayanagar 1st Stage, Mysuru",
        "landmark": "Behind Suryodaya Bakery",
        "daily_quantity_ml": 500,
        "user_name": "Joseph Thomas",
        "phone": "0000000106",
        "pin": "1234",
    },
    {
        "household_name": "Bhat",
        "address": "11, 6th Main, Vijayanagar 3rd Stage, Mysuru",
        "landmark": "Near Yoga Narasimha Temple",
        "daily_quantity_ml": 1000,
        "user_name": "Raghu Bhat",
        "phone": "0000000107",
        "pin": "1234",
    },
    {
        "household_name": "Reddy",
        "address": "35, 9th Cross, Vijayanagar 4th Stage, Mysuru",
        "landmark": "Opposite Vijayanagar Sports Club",
        "daily_quantity_ml": 2000,
        "user_name": "Lakshmi Reddy",
        "phone": "0000000108",
        "pin": "1234",
    },
]

DEMO_STAFF = {
    "name": "Ramesh Delivery Staff",
    "phone": "0000000201",
    "pin": "2345",
    "role": "staff",
}

DEMO_OWNER = {
    "name": "Gokula Dairy Owner",
    "phone": "0000000901",
    "pin": "9999",
    "role": "owner",
}

DEMO_PAUSES = [
    ("Khan", date(2026, 11, 5), date(2026, 11, 9)),
    ("Reddy", date(2026, 11, 20), date(2026, 11, 22)),
    ("Khan", date(2026, 12, 10), date(2026, 12, 12)),
]


def _get_or_create_staff_or_owner(db: Session, spec: dict) -> tuple[User, bool]:
    user = db.scalar(select(User).where(User.phone == spec["phone"]))
    if user is not None:
        return user, False

    user = User(
        name=spec["name"],
        phone=spec["phone"],
        pin_hash=hash_pin(spec["pin"]),
        role=spec["role"],
        household_id=None,
    )
    db.add(user)
    db.flush()
    return user, True


def _date_is_paused(target_date: date, active_pauses: list[PausePeriod]) -> bool:
    for pause in active_pauses:
        if pause.cancelled_at is not None:
            continue
        if pause.start_date <= target_date and (pause.end_date is None or target_date <= pause.end_date):
            return True
    return False


def _iter_dates(start: date, end: date) -> list[date]:
    days = (end - start).days
    if days < 0:
        return []
    return [start + timedelta(days=offset) for offset in range(days + 1)]


def seed_demo_data(db: Session, today_ist: date | None = None) -> dict[str, int]:
    """Seed demo households, users, pauses, and deliveries without overwriting user changes."""
    if today_ist is None:
        today_ist = datetime.now(BUSINESS_TIMEZONE).date()

    households_by_name: dict[str, Household] = {}
    users_by_household_name: dict[str, User] = {}
    created_households = 0
    created_users = 0
    created_pauses = 0
    created_deliveries = 0

    staff_user, staff_created = _get_or_create_staff_or_owner(db, DEMO_STAFF)
    if staff_created:
        created_users += 1

    _, owner_created = _get_or_create_staff_or_owner(db, DEMO_OWNER)
    if owner_created:
        created_users += 1

    for item in DEMO_HOUSEHOLDS:
        existing_user = db.scalar(select(User).where(User.phone == item["phone"]))
        household = None
        if existing_user is not None and existing_user.household_id is not None:
            household = db.get(Household, existing_user.household_id)

        if household is None:
            household = db.scalar(
                select(Household).where(Household.household_name == item["household_name"])
            )

        if household is None:
            household = Household(
                household_name=item["household_name"],
                address=item["address"],
                landmark=item["landmark"],
                daily_quantity_ml=item["daily_quantity_ml"],
                start_date=DEMO_START_DATE,
                is_active=True,
            )
            db.add(household)
            db.flush()
            created_households += 1

        if existing_user is None:
            existing_user = User(
                name=item["user_name"],
                phone=item["phone"],
                pin_hash=hash_pin(item["pin"]),
                role="household",
                household_id=household.id,
            )
            db.add(existing_user)
            db.flush()
            created_users += 1

        households_by_name[item["household_name"]] = household
        users_by_household_name[item["household_name"]] = existing_user

    # Create demo pause records before generating deliveries.
    # If any pause history record (even cancelled/shortened) exists for (household, start_date), skip.
    for household_name, pause_start, pause_end in DEMO_PAUSES:
        household = households_by_name[household_name]
        customer_user = users_by_household_name[household_name]
        existing_pause = db.scalar(
            select(PausePeriod).where(
                PausePeriod.household_id == household.id,
                PausePeriod.start_date == pause_start,
            )
        )
        if existing_pause is None:
            db.add(
                PausePeriod(
                    household_id=household.id,
                    start_date=pause_start,
                    end_date=pause_end,
                    created_by=customer_user.id,
                )
            )
            db.flush()
            created_pauses += 1

    # Determine dates to seed for Nov 2026 and Dec 2026 (Dec 1 through yesterday, capped at Dec 31).
    nov_dates = _iter_dates(date(2026, 11, 1), date(2026, 11, 30))
    yesterday_ist = today_ist - timedelta(days=1)
    dec_end = min(yesterday_ist, date(2026, 12, 31))
    dec_dates = _iter_dates(date(2026, 12, 1), dec_end) if dec_end >= date(2026, 12, 1) else []
    target_dates = nov_dates + dec_dates

    for household in households_by_name.values():
        # Inactive households are excluded from future seed generation while preserving history.
        if not household.is_active:
            continue

        active_pauses = list(
            db.scalars(
                select(PausePeriod).where(
                    PausePeriod.household_id == household.id,
                    PausePeriod.cancelled_at.is_(None),
                )
            )
        )
        existing_dates = set(
            db.scalars(
                select(Delivery.delivery_date).where(Delivery.household_id == household.id)
            )
        )

        for delivery_date in target_dates:
            if delivery_date < household.start_date:
                continue
            if delivery_date in existing_dates:
                continue
            if _date_is_paused(delivery_date, active_pauses):
                continue

            db.add(
                Delivery(
                    household_id=household.id,
                    delivery_date=delivery_date,
                    quantity_ml=household.daily_quantity_ml,
                    price_per_litre_paise=MILK_PRICE_PER_LITRE_PAISE,
                    status="delivered",
                    marked_by=staff_user.id,
                )
            )
            created_deliveries += 1

    db.commit()
    return {
        "created_households": created_households,
        "created_users": created_users,
        "created_pauses": created_pauses,
        "created_deliveries": created_deliveries,
    }


def main() -> None:
    session_factory = get_session_factory()
    with session_factory() as db:
        summary = seed_demo_data(db)
    print(f"Seed complete: {summary}")


if __name__ == "__main__":
    main()
