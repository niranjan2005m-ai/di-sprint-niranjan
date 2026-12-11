"""SQLAlchemy database models for Gokula MilkFlow."""

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utc_now() -> datetime:
    """Return the current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class Household(Base):
    """A customer household subscribed to daily milk delivery."""

    __tablename__ = "households"
    __table_args__ = (
        CheckConstraint("daily_quantity_ml > 0", name="ck_households_daily_quantity_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    household_name: Mapped[str] = mapped_column(String(120), nullable=False)
    address: Mapped[str] = mapped_column(String(255), nullable=False)
    landmark: Mapped[str | None] = mapped_column(String(255), nullable=True)
    daily_quantity_ml: Mapped[int] = mapped_column(Integer, nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    users: Mapped[list["User"]] = relationship(back_populates="household")
    pause_periods: Mapped[list["PausePeriod"]] = relationship(back_populates="household")
    deliveries: Mapped[list["Delivery"]] = relationship(back_populates="household")
    messages: Mapped[list["Message"]] = relationship(back_populates="household")


class User(Base):
    """Application user: household customer, delivery staff, or dairy owner."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('household', 'staff', 'owner')", name="ck_users_role"),
        CheckConstraint(
            "(role = 'household' AND household_id IS NOT NULL) OR "
            "(role IN ('staff', 'owner') AND household_id IS NULL)",
            name="ck_users_role_household_link",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str] = mapped_column(String(20), unique=True, index=True, nullable=False)
    pin_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    household_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("households.id", ondelete="RESTRICT"),
        index=True,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    household: Mapped[Household | None] = relationship(back_populates="users")
    marked_deliveries: Mapped[list["Delivery"]] = relationship(back_populates="marked_by_user")
    created_pauses: Mapped[list["PausePeriod"]] = relationship(back_populates="created_by_user")
    delivery_corrections: Mapped[list["DeliveryCorrection"]] = relationship(back_populates="owner_user")


class Delivery(Base):
    """Recorded delivery outcome ('delivered' or 'not_delivered') for a household and date."""

    __tablename__ = "deliveries"
    __table_args__ = (
        UniqueConstraint("household_id", "delivery_date", name="uq_deliveries_household_date"),
        CheckConstraint("quantity_ml > 0", name="ck_deliveries_quantity_positive"),
        CheckConstraint("price_per_litre_paise > 0", name="ck_deliveries_price_positive"),
        CheckConstraint("status IN ('delivered', 'not_delivered')", name="ck_deliveries_status"),
        CheckConstraint(
            "status != 'not_delivered' OR "
            "(not_delivered_reason IS NOT NULL AND length(trim(not_delivered_reason)) > 0)",
            name="ck_deliveries_not_delivered_reason",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    household_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("households.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    delivery_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    quantity_ml: Mapped[int] = mapped_column(Integer, nullable=False)
    price_per_litre_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    marked_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    not_delivered_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )

    household: Mapped[Household] = relationship(back_populates="deliveries")
    marked_by_user: Mapped[User] = relationship(back_populates="marked_deliveries")
    corrections: Mapped[list["DeliveryCorrection"]] = relationship(back_populates="delivery")
    messages: Mapped[list["Message"]] = relationship(back_populates="delivery")


class Message(Base):
    """Household messages, missed-delivery reports, and pause requests."""

    __tablename__ = "messages"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    household_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("households.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    delivery_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("deliveries.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    delivery_date: Mapped[date | None] = mapped_column(Date, index=True, nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    message_type: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    household: Mapped[Household] = relationship(back_populates="messages")
    delivery: Mapped[Delivery | None] = relationship(back_populates="messages")
    pause_periods: Mapped[list["PausePeriod"]] = relationship(back_populates="message")


class PausePeriod(Base):
    """Inclusive pause window for a household; NULL end_date means paused until resumed."""

    __tablename__ = "pause_periods"
    __table_args__ = (
        CheckConstraint("end_date IS NULL OR end_date >= start_date", name="ck_pause_periods_date_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    household_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("households.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    start_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("messages.id", ondelete="SET NULL"),
        nullable=True,
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    household: Mapped[Household] = relationship(back_populates="pause_periods")
    created_by_user: Mapped[User] = relationship(back_populates="created_pauses")
    message: Mapped[Message | None] = relationship(back_populates="pause_periods")


class DeliveryCorrection(Base):
    """Immutable audit record for every owner resolution or correction of a delivery."""

    __tablename__ = "delivery_corrections"
    __table_args__ = (
        CheckConstraint(
            "original_status IN ('unmarked', 'delivered', 'not_delivered')",
            name="ck_delivery_corrections_original_status",
        ),
        CheckConstraint(
            "corrected_status IN ('delivered', 'not_delivered')",
            name="ck_delivery_corrections_corrected_status",
        ),
        CheckConstraint(
            "length(trim(correction_reason)) > 0",
            name="ck_delivery_corrections_reason_nonempty",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    delivery_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("deliveries.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    original_status: Mapped[str] = mapped_column(String(20), nullable=False)
    corrected_status: Mapped[str] = mapped_column(String(20), nullable=False)
    correction_reason: Mapped[str] = mapped_column(Text, nullable=False)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    corrected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    delivery: Mapped[Delivery] = relationship(back_populates="corrections")
    owner_user: Mapped[User] = relationship(back_populates="delivery_corrections")
