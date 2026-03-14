import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Integer, String, Text
from shared.models.base import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from shared.models.base import Base, TimestampMixin


class DisputeReason(str, enum.Enum):
    ITEM_NOT_RECEIVED = "ITEM_NOT_RECEIVED"
    WRONG_ITEM = "WRONG_ITEM"
    DAMAGED_ITEM = "DAMAGED_ITEM"
    CUSTOMS_SEIZED = "CUSTOMS_SEIZED"
    TRAVELER_NO_SHOW = "TRAVELER_NO_SHOW"
    REQUESTER_NO_SHOW = "REQUESTER_NO_SHOW"


class DisputeStatus(str, enum.Enum):
    FILED = "FILED"
    EVIDENCE_COLLECTION = "EVIDENCE_COLLECTION"
    AI_REVIEW = "AI_REVIEW"
    HUMAN_REVIEW = "HUMAN_REVIEW"
    RESOLVED = "RESOLVED"
    APPEALED = "APPEALED"
    APPEAL_RESOLVED = "APPEAL_RESOLVED"


class DisputeResolution(str, enum.Enum):
    FULL_REFUND = "FULL_REFUND"
    PARTIAL_REFUND = "PARTIAL_REFUND"
    RELEASE_TO_TRAVELER = "RELEASE_TO_TRAVELER"
    NO_ACTION = "NO_ACTION"


class DisputeEvidenceType(str, enum.Enum):
    CHAT_LOG = "CHAT_LOG"
    FLIGHT_RECORD = "FLIGHT_RECORD"
    RECEIPT = "RECEIPT"
    QR_SCAN_LOG = "QR_SCAN_LOG"
    GPS_PROOF = "GPS_PROOF"
    HANDOFF_PHOTO = "HANDOFF_PHOTO"
    TRANSACTION_HISTORY = "TRANSACTION_HISTORY"
    TRUST_SCORE_RECORD = "TRUST_SCORE_RECORD"
    USER_STATEMENT = "USER_STATEMENT"
    OTHER = "OTHER"


class Dispute(Base, TimestampMixin):
    __tablename__ = "disputes"

    transaction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), nullable=False, index=True
    )
    filed_by_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("users.id"), nullable=False, index=True
    )
    against_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("users.id"), nullable=False, index=True
    )
    reason: Mapped[DisputeReason] = mapped_column(
        Enum(DisputeReason, name="dispute_reason_enum", create_constraint=True),
        nullable=False,
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[DisputeStatus] = mapped_column(
        Enum(DisputeStatus, name="dispute_status_enum", create_constraint=True),
        nullable=False,
        default=DisputeStatus.FILED,
        server_default=DisputeStatus.FILED.value,
        index=True,
    )
    resolution: Mapped[DisputeResolution | None] = mapped_column(
        Enum(DisputeResolution, name="dispute_resolution_enum", create_constraint=True),
        nullable=True,
    )
    refund_amount_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    evidence_deadline: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    resolved_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    appeal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    appeal_deadline: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    evidence: Mapped[list["DisputeEvidence"]] = relationship(
        back_populates="dispute", cascade="all, delete-orphan", lazy="selectin"
    )


class DisputeEvidence(Base, TimestampMixin):
    __tablename__ = "dispute_evidence"

    dispute_id: Mapped[uuid.UUID] = mapped_column(
        UUID(),
        ForeignKey("disputes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    submitted_by_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("users.id"), nullable=False
    )
    evidence_type: Mapped[DisputeEvidenceType] = mapped_column(
        Enum(
            DisputeEvidenceType,
            name="dispute_evidence_type_enum",
            create_constraint=True,
        ),
        nullable=False,
    )
    s3_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_auto_collected: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )

    dispute: Mapped["Dispute"] = relationship(back_populates="evidence")
