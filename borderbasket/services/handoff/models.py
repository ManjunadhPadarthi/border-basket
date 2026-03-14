import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, Float, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSON
from shared.models.base import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from shared.models.base import Base, TimestampMixin


class HandoffStatus(str, enum.Enum):
    PENDING = "PENDING"
    QR_GENERATED = "QR_GENERATED"
    PIN_SENT = "PIN_SENT"
    VERIFIED = "VERIFIED"
    CONFIRMED = "CONFIRMED"
    DISPUTED = "DISPUTED"
    EXPIRED = "EXPIRED"


class EvidenceType(str, enum.Enum):
    PHOTO = "PHOTO"
    GPS_LOG = "GPS_LOG"
    DEVICE_FINGERPRINT = "DEVICE_FINGERPRINT"


class Handoff(Base, TimestampMixin):
    __tablename__ = "handoffs"

    transaction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), unique=True, nullable=False, index=True
    )
    requester_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("users.id"), nullable=False, index=True
    )
    traveler_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("users.id"), nullable=False, index=True
    )
    qr_code_data: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    qr_code_s3_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    pin_code: Mapped[str] = mapped_column(String(6), nullable=False)
    pin_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[HandoffStatus] = mapped_column(
        Enum(HandoffStatus, name="handoff_status_enum", create_constraint=True),
        nullable=False,
        default=HandoffStatus.PENDING,
        server_default=HandoffStatus.PENDING.value,
        index=True,
    )
    meeting_location: Mapped[str | None] = mapped_column(Text, nullable=True)
    qr_expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    auto_confirm_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )

    evidence: Mapped[list["HandoffEvidence"]] = relationship(
        back_populates="handoff", cascade="all, delete-orphan", lazy="selectin"
    )
    gps_logs: Mapped[list["GPSLog"]] = relationship(
        back_populates="handoff", cascade="all, delete-orphan", lazy="selectin"
    )


class HandoffEvidence(Base, TimestampMixin):
    __tablename__ = "handoff_evidence"

    handoff_id: Mapped[uuid.UUID] = mapped_column(
        UUID(),
        ForeignKey("handoffs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("users.id"), nullable=False
    )
    evidence_type: Mapped[EvidenceType] = mapped_column(
        Enum(EvidenceType, name="evidence_type_enum", create_constraint=True),
        nullable=False,
    )
    s3_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    gps_latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    gps_longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    device_info: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    handoff: Mapped["Handoff"] = relationship(back_populates="evidence")


class GPSLog(Base, TimestampMixin):
    __tablename__ = "gps_logs"

    handoff_id: Mapped[uuid.UUID] = mapped_column(
        UUID(),
        ForeignKey("handoffs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("users.id"), nullable=False, index=True
    )
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    accuracy_meters: Mapped[float | None] = mapped_column(Float, nullable=True)

    handoff: Mapped["Handoff"] = relationship(back_populates="gps_logs")
