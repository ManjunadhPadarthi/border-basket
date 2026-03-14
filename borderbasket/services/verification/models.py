import enum
import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, Enum, Float, ForeignKey, Integer, String, Text
from shared.models.base import UUID
from sqlalchemy.orm import Mapped, mapped_column

from shared.models.base import Base, TimestampMixin


class FlightVerificationStatus(str, enum.Enum):
    PENDING = "PENDING"
    OCR_COMPLETE = "OCR_COMPLETE"
    API_VERIFIED = "API_VERIFIED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    MANUAL_REVIEW = "MANUAL_REVIEW"


class ReceiptVerificationStatus(str, enum.Enum):
    PENDING = "PENDING"
    OCR_COMPLETE = "OCR_COMPLETE"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"
    MANUAL_REVIEW = "MANUAL_REVIEW"


class FlightVerification(Base, TimestampMixin):
    __tablename__ = "flight_verifications"

    trip_id: Mapped[uuid.UUID] = mapped_column(
        UUID(),
        ForeignKey("trips.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    traveler_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("users.id"), nullable=False, index=True
    )
    passenger_name_extracted: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )
    flight_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    departure_city: Mapped[str | None] = mapped_column(String(255), nullable=True)
    arrival_city: Mapped[str | None] = mapped_column(String(255), nullable=True)
    departure_datetime: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    booking_reference_pnr: Mapped[str | None] = mapped_column(
        String(20), nullable=True, index=True
    )
    name_match_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[FlightVerificationStatus] = mapped_column(
        Enum(FlightVerificationStatus, name="flight_verification_status"),
        nullable=False,
        default=FlightVerificationStatus.PENDING,
    )
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    s3_key: Mapped[str] = mapped_column(String(512), nullable=False)
    raw_ocr_text: Mapped[str | None] = mapped_column(Text, nullable=True)


class ReceiptVerification(Base, TimestampMixin):
    __tablename__ = "receipt_verifications"

    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(),
        ForeignKey("delivery_requests.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    traveler_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("users.id"), nullable=False, index=True
    )
    store_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    item_name_extracted: Mapped[str | None] = mapped_column(String(255), nullable=True)
    price_extracted_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    purchase_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[ReceiptVerificationStatus] = mapped_column(
        Enum(ReceiptVerificationStatus, name="receipt_verification_status"),
        nullable=False,
        default=ReceiptVerificationStatus.PENDING,
    )
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    s3_key: Mapped[str] = mapped_column(String(512), nullable=False)
    raw_ocr_text: Mapped[str | None] = mapped_column(Text, nullable=True)
