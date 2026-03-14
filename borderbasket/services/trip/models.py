import enum
import uuid

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    String,
    Text,
)
from shared.models.base import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from shared.models.base import Base, TimestampMixin


class TripStatus(str, enum.Enum):
    PENDING_VERIFICATION = "PENDING_VERIFICATION"
    ACTIVE = "ACTIVE"
    IN_TRANSIT = "IN_TRANSIT"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


VALID_STATUS_TRANSITIONS: dict[TripStatus, set[TripStatus]] = {
    TripStatus.PENDING_VERIFICATION: {TripStatus.ACTIVE, TripStatus.CANCELLED},
    TripStatus.ACTIVE: {TripStatus.IN_TRANSIT, TripStatus.CANCELLED},
    TripStatus.IN_TRANSIT: {TripStatus.COMPLETED, TripStatus.CANCELLED},
    TripStatus.COMPLETED: set(),
    TripStatus.CANCELLED: set(),
}


class Trip(Base, TimestampMixin):
    __tablename__ = "trips"

    traveler_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("users.id"), nullable=False, index=True
    )
    origin_city: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    destination_city: Mapped[str] = mapped_column(
        String(255), nullable=False, index=True
    )
    travel_date: Mapped[None] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    available_capacity_kg: Mapped[float] = mapped_column(Float, nullable=False)
    item_size_limit: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[TripStatus] = mapped_column(
        Enum(TripStatus, name="trip_status"),
        nullable=False,
        default=TripStatus.PENDING_VERIFICATION,
        index=True,
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_locked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    documents: Mapped[list["TripDocument"]] = relationship(
        back_populates="trip", cascade="all, delete-orphan", lazy="selectin"
    )


class TripDocument(Base, TimestampMixin):
    __tablename__ = "trip_documents"

    trip_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("trips.id", ondelete="CASCADE"), nullable=False
    )
    s3_key: Mapped[str] = mapped_column(String(512), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)

    trip: Mapped["Trip"] = relationship(back_populates="documents")
