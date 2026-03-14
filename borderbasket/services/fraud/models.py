import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from shared.models.base import UUID, Base, TimestampMixin


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class RoleUsed(str, enum.Enum):
    TRAVELER = "TRAVELER"
    REQUESTER = "REQUESTER"
    AGENT = "AGENT"


class AMLStatus(str, enum.Enum):
    PENDING = "PENDING"
    CLEARED = "CLEARED"
    FLAGGED = "FLAGGED"
    BLOCKED = "BLOCKED"


class FraudCaseType(str, enum.Enum):
    COLLUSION = "COLLUSION"
    ACCOUNT_TAKEOVER = "ACCOUNT_TAKEOVER"
    IDENTITY_FRAUD = "IDENTITY_FRAUD"
    VELOCITY_ABUSE = "VELOCITY_ABUSE"
    AML_FLAG = "AML_FLAG"
    DEVICE_SHARING = "DEVICE_SHARING"


class FraudSeverity(str, enum.Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class FraudCaseStatus(str, enum.Enum):
    OPEN = "OPEN"
    INVESTIGATING = "INVESTIGATING"
    CONFIRMED = "CONFIRMED"
    DISMISSED = "DISMISSED"


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class DeviceFingerprint(Base, TimestampMixin):
    __tablename__ = "device_fingerprints"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), nullable=False, index=True
    )
    fingerprint_hash: Mapped[str] = mapped_column(
        String(255), nullable=False, index=True
    )
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    platform: Mapped[str | None] = mapped_column(String(100), nullable=True)
    screen_resolution: Mapped[str | None] = mapped_column(
        String(50), nullable=True
    )
    timezone: Mapped[str | None] = mapped_column(String(100), nullable=True)
    language: Mapped[str | None] = mapped_column(String(20), nullable=True)
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    role_used: Mapped[str] = mapped_column(String(20), nullable=False)


class IPLog(Base, TimestampMixin):
    __tablename__ = "ip_logs"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), nullable=False, index=True
    )
    ip_address: Mapped[str] = mapped_column(
        String(45), nullable=False, index=True
    )
    country: Mapped[str | None] = mapped_column(String(100), nullable=True)
    city: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_vpn: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_proxy: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    action: Mapped[str] = mapped_column(String(100), nullable=False)


class VelocityRecord(Base, TimestampMixin):
    __tablename__ = "velocity_records"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), nullable=False, index=True
    )
    action_type: Mapped[str] = mapped_column(String(100), nullable=False)
    window_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    window_end: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class AMLScreening(Base, TimestampMixin):
    __tablename__ = "aml_screenings"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), nullable=False, index=True
    )
    transaction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), nullable=False, index=True
    )
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default="USD"
    )
    screening_status: Mapped[AMLStatus] = mapped_column(
        Enum(AMLStatus, name="aml_status_enum", create_constraint=True),
        nullable=False,
        default=AMLStatus.PENDING,
        server_default=AMLStatus.PENDING.value,
        index=True,
    )
    risk_indicators: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class FraudCase(Base, TimestampMixin):
    __tablename__ = "fraud_cases"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), nullable=False, index=True
    )
    case_type: Mapped[FraudCaseType] = mapped_column(
        Enum(FraudCaseType, name="fraud_case_type_enum", create_constraint=True),
        nullable=False,
    )
    severity: Mapped[FraudSeverity] = mapped_column(
        Enum(FraudSeverity, name="fraud_severity_enum", create_constraint=True),
        nullable=False,
        default=FraudSeverity.MEDIUM,
        server_default=FraudSeverity.MEDIUM.value,
    )
    status: Mapped[FraudCaseStatus] = mapped_column(
        Enum(FraudCaseStatus, name="fraud_case_status_enum", create_constraint=True),
        nullable=False,
        default=FraudCaseStatus.OPEN,
        server_default=FraudCaseStatus.OPEN.value,
        index=True,
    )
    evidence: Mapped[dict] = mapped_column(JSON, nullable=False)
    auto_action_taken: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )
    investigator_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
