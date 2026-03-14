import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from shared.models.base import UUID, Base, TimestampMixin


class ChargebackStatus(str, enum.Enum):
    OPENED = "OPENED"
    EVIDENCE_SUBMITTED = "EVIDENCE_SUBMITTED"
    WON = "WON"
    LOST = "LOST"
    EXPIRED = "EXPIRED"


class HoldTier(str, enum.Enum):
    NEW_USER = "NEW_USER"
    ESTABLISHED = "ESTABLISHED"
    ELITE = "ELITE"


class FraudFlagType(str, enum.Enum):
    FRIENDLY_FRAUD = "FRIENDLY_FRAUD"
    IP_MISMATCH = "IP_MISMATCH"
    VELOCITY = "VELOCITY"
    DEVICE_MULTI_ACCOUNT = "DEVICE_MULTI_ACCOUNT"
    BIN_ABUSE = "BIN_ABUSE"


class ChargebackRecord(Base, TimestampMixin):
    __tablename__ = "chargeback_records"

    transaction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), nullable=False, index=True
    )
    stripe_dispute_id: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default="USD"
    )
    reason_code: Mapped[str] = mapped_column(String(100), nullable=False)
    reason_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[ChargebackStatus] = mapped_column(
        Enum(ChargebackStatus, name="chargeback_status_enum", create_constraint=True),
        nullable=False,
        default=ChargebackStatus.OPENED,
        server_default=ChargebackStatus.OPENED.value,
        index=True,
    )
    evidence_bundle_key: Mapped[str | None] = mapped_column(
        String(512), nullable=True
    )
    auto_submitted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), nullable=False, index=True
    )


class EvidenceBundle(Base, TimestampMixin):
    __tablename__ = "evidence_bundles"

    chargeback_id: Mapped[uuid.UUID] = mapped_column(
        UUID(),
        ForeignKey("chargeback_records.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    transaction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), nullable=False, index=True
    )
    kyc_evidence: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    payment_evidence: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    delivery_evidence: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    handoff_evidence: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    photo_evidence: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    receipt_evidence: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    chat_evidence: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    tos_acceptance: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    pdf_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    generated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class PayoutHold(Base, TimestampMixin):
    __tablename__ = "payout_holds"

    transaction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), nullable=False, index=True
    )
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    hold_tier: Mapped[HoldTier] = mapped_column(
        Enum(HoldTier, name="hold_tier_enum", create_constraint=True),
        nullable=False,
    )
    hold_days: Mapped[int] = mapped_column(Integer, nullable=False)
    release_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    released: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    frozen: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class FraudFlag(Base, TimestampMixin):
    __tablename__ = "fraud_flags"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), nullable=False, index=True
    )
    flag_type: Mapped[FraudFlagType] = mapped_column(
        Enum(FraudFlagType, name="fraud_flag_type_enum", create_constraint=True),
        nullable=False,
    )
    details: Mapped[dict] = mapped_column(JSON, nullable=False)
    auto_action: Mapped[str | None] = mapped_column(String(50), nullable=True)
    resolved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
