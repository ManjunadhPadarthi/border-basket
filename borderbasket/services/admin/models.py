import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from shared.models.base import UUID, Base, TimestampMixin


class AdminActionType(str, enum.Enum):
    USER_SUSPEND = "USER_SUSPEND"
    USER_BAN = "USER_BAN"
    USER_VERIFY = "USER_VERIFY"
    KYC_APPROVE = "KYC_APPROVE"
    KYC_REJECT = "KYC_REJECT"
    DISPUTE_RESOLVE = "DISPUTE_RESOLVE"
    AGENT_SUSPEND = "AGENT_SUSPEND"
    AGENT_APPROVE = "AGENT_APPROVE"
    CHARGEBACK_RESPOND = "CHARGEBACK_RESPOND"
    FEATURE_FLAG_TOGGLE = "FEATURE_FLAG_TOGGLE"
    CONTENT_MODERATE = "CONTENT_MODERATE"


class ContentType(str, enum.Enum):
    CHAT_MESSAGE = "CHAT_MESSAGE"
    REVIEW = "REVIEW"
    PROFILE_PHOTO = "PROFILE_PHOTO"
    DOCUMENT = "DOCUMENT"


class ModerationStatus(str, enum.Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    ESCALATED = "ESCALATED"


class AlertType(str, enum.Enum):
    CHARGEBACK_RATE = "CHARGEBACK_RATE"
    FRAUD_SPIKE = "FRAUD_SPIKE"
    SERVICE_DOWN = "SERVICE_DOWN"
    HIGH_DISPUTE_RATE = "HIGH_DISPUTE_RATE"
    VOLUME_ANOMALY = "VOLUME_ANOMALY"


class AlertSeverity(str, enum.Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class AdminAction(Base, TimestampMixin):
    __tablename__ = "admin_actions"

    admin_id: Mapped[uuid.UUID] = mapped_column(UUID(), nullable=False, index=True)
    action_type: Mapped[AdminActionType] = mapped_column(
        Enum(AdminActionType, name="admin_action_type_enum", create_constraint=True),
        nullable=False,
        index=True,
    )
    target_type: Mapped[str] = mapped_column(String(50), nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(UUID(), nullable=False, index=True)
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class FeatureFlag(Base, TimestampMixin):
    __tablename__ = "feature_flags"

    name: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False, index=True
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    rollout_percentage: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0"
    )
    conditions: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    changed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(), nullable=True)


class ModerationQueue(Base, TimestampMixin):
    __tablename__ = "moderation_queue"

    content_type: Mapped[ContentType] = mapped_column(
        Enum(ContentType, name="content_type_enum", create_constraint=True),
        nullable=False,
    )
    content_id: Mapped[uuid.UUID] = mapped_column(UUID(), nullable=False, index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(), nullable=False, index=True)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    flagged_content: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[ModerationStatus] = mapped_column(
        Enum(ModerationStatus, name="moderation_status_enum", create_constraint=True),
        nullable=False,
        default=ModerationStatus.PENDING,
        server_default=ModerationStatus.PENDING.value,
        index=True,
    )
    moderator_id: Mapped[uuid.UUID | None] = mapped_column(UUID(), nullable=True)
    moderated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class SystemAlert(Base, TimestampMixin):
    __tablename__ = "system_alerts"

    alert_type: Mapped[AlertType] = mapped_column(
        Enum(AlertType, name="alert_type_enum", create_constraint=True),
        nullable=False,
        index=True,
    )
    severity: Mapped[AlertSeverity] = mapped_column(
        Enum(AlertSeverity, name="alert_severity_enum", create_constraint=True),
        nullable=False,
        default=AlertSeverity.WARNING,
        server_default=AlertSeverity.WARNING.value,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    is_acknowledged: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    acknowledged_by: Mapped[uuid.UUID | None] = mapped_column(UUID(), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
