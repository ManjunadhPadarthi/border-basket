import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, Float, ForeignKey, Integer, String, Text
from shared.models.base import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from shared.models.base import Base, TimestampMixin


class RequestStatus(str, enum.Enum):
    OPEN = "OPEN"
    MATCHED = "MATCHED"
    ACCEPTED = "ACCEPTED"
    IN_TRANSIT = "IN_TRANSIT"
    DELIVERED = "DELIVERED"
    COMPLETED = "COMPLETED"
    DISPUTED = "DISPUTED"
    CANCELLED = "CANCELLED"


class MatchStatus(str, enum.Enum):
    PROPOSED = "PROPOSED"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"


class NegotiationStatus(str, enum.Enum):
    PENDING = "PENDING"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    COUNTER = "COUNTER"
    EXPIRED = "EXPIRED"


class DeliveryRequest(Base, TimestampMixin):
    __tablename__ = "delivery_requests"

    requester_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("users.id"), nullable=False, index=True
    )
    item_name: Mapped[str] = mapped_column(String(255), nullable=False)
    item_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    estimated_value_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    estimated_weight_kg: Mapped[float | None] = mapped_column(Float, nullable=True)
    destination_address: Mapped[str] = mapped_column(Text, nullable=False)
    max_budget_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[RequestStatus] = mapped_column(
        Enum(RequestStatus, name="request_status"),
        nullable=False,
        default=RequestStatus.OPEN,
        index=True,
    )
    matched_trip_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(), ForeignKey("trips.id"), nullable=True
    )
    matched_traveler_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(), ForeignKey("users.id"), nullable=True
    )

    photos: Mapped[list["RequestPhoto"]] = relationship(
        back_populates="request", cascade="all, delete-orphan", lazy="selectin"
    )
    matches: Mapped[list["Match"]] = relationship(
        back_populates="request", cascade="all, delete-orphan", lazy="selectin"
    )


class RequestPhoto(Base, TimestampMixin):
    __tablename__ = "request_photos"

    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(),
        ForeignKey("delivery_requests.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    s3_key: Mapped[str] = mapped_column(String(512), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)

    request: Mapped["DeliveryRequest"] = relationship(back_populates="photos")


class Match(Base, TimestampMixin):
    __tablename__ = "matches"

    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(),
        ForeignKey("delivery_requests.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    trip_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("trips.id"), nullable=False, index=True
    )
    score: Mapped[float] = mapped_column(Float, nullable=False)
    delivery_fee_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[MatchStatus] = mapped_column(
        Enum(MatchStatus, name="match_status"),
        nullable=False,
        default=MatchStatus.PROPOSED,
    )

    request: Mapped["DeliveryRequest"] = relationship(back_populates="matches")
    negotiations: Mapped[list["Negotiation"]] = relationship(
        back_populates="match", cascade="all, delete-orphan", lazy="selectin"
    )


class Negotiation(Base, TimestampMixin):
    __tablename__ = "negotiations"

    match_id: Mapped[uuid.UUID] = mapped_column(
        UUID(),
        ForeignKey("matches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    proposed_by: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("users.id"), nullable=False
    )
    delivery_fee_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[NegotiationStatus] = mapped_column(
        Enum(NegotiationStatus, name="negotiation_status"),
        nullable=False,
        default=NegotiationStatus.PENDING,
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    match: Mapped["Match"] = relationship(back_populates="negotiations")
