"""
User activity audit log — persisted to the database.

Every meaningful user action (login, trip creation, payment, etc.) is recorded
with who did it, what they did, what entity was affected, and contextual metadata.

Usage in any service:
    from shared.audit import audit, AuditAction
    await audit(db, action=AuditAction.TRIP_CREATED, user_id=user.id,
                resource_type="trip", resource_id=trip.id,
                detail="bangalore → new york, 10kg")
"""

import enum
import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, Enum, Index, String, Text, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from shared.logging_config import correlation_id_var
from shared.models.base import UUID, Base, TimestampMixin

logger = logging.getLogger("audit")


class AuditAction(str, enum.Enum):
    # Auth
    USER_REGISTERED = "USER_REGISTERED"
    USER_LOGGED_IN = "USER_LOGGED_IN"
    USER_LOGGED_OUT = "USER_LOGGED_OUT"
    USER_TOKEN_REFRESHED = "USER_TOKEN_REFRESHED"
    USER_2FA_SETUP = "USER_2FA_SETUP"
    USER_2FA_VERIFIED = "USER_2FA_VERIFIED"

    # Profile
    PROFILE_UPDATED = "PROFILE_UPDATED"
    KYC_UPLOADED = "KYC_UPLOADED"
    KYC_APPROVED = "KYC_APPROVED"
    KYC_REJECTED = "KYC_REJECTED"

    # Trips
    TRIP_CREATED = "TRIP_CREATED"
    TRIP_STATUS_CHANGED = "TRIP_STATUS_CHANGED"
    TRIP_DOCUMENT_UPLOADED = "TRIP_DOCUMENT_UPLOADED"

    # Requests
    REQUEST_CREATED = "REQUEST_CREATED"
    REQUEST_PHOTO_UPLOADED = "REQUEST_PHOTO_UPLOADED"
    REQUEST_MATCHED = "REQUEST_MATCHED"

    # Negotiations
    NEGOTIATION_STARTED = "NEGOTIATION_STARTED"
    NEGOTIATION_RESPONDED = "NEGOTIATION_RESPONDED"

    # Escrow / Payments
    ESCROW_CREATED = "ESCROW_CREATED"
    ESCROW_LOCKED = "ESCROW_LOCKED"
    ESCROW_RELEASED = "ESCROW_RELEASED"
    ESCROW_REFUNDED = "ESCROW_REFUNDED"

    # Handoff
    HANDOFF_INITIATED = "HANDOFF_INITIATED"
    HANDOFF_COMPLETED = "HANDOFF_COMPLETED"
    HANDOFF_DISPUTED = "HANDOFF_DISPUTED"

    # Ratings
    RATING_SUBMITTED = "RATING_SUBMITTED"

    # Chat
    CHAT_MESSAGE_SENT = "CHAT_MESSAGE_SENT"
    CHAT_VIOLATION = "CHAT_VIOLATION"

    # Disputes
    DISPUTE_FILED = "DISPUTE_FILED"
    DISPUTE_RESOLVED = "DISPUTE_RESOLVED"

    # Verification
    FLIGHT_VERIFIED = "FLIGHT_VERIFIED"
    RECEIPT_VERIFIED = "RECEIPT_VERIFIED"

    # Insurance
    INSURANCE_POLICY_CREATED = "INSURANCE_POLICY_CREATED"
    INSURANCE_CLAIM_FILED = "INSURANCE_CLAIM_FILED"

    # Finance
    LOAN_ISSUED = "LOAN_ISSUED"
    LOAN_REPAID = "LOAN_REPAID"

    # B2B
    COMPANY_CREATED = "COMPANY_CREATED"
    TEAM_MEMBER_ADDED = "TEAM_MEMBER_ADDED"

    # Delivery Agents
    AGENT_REGISTERED = "AGENT_REGISTERED"
    AGENT_ASSIGNMENT_CREATED = "AGENT_ASSIGNMENT_CREATED"
    AGENT_DELIVERY_CONFIRMED = "AGENT_DELIVERY_CONFIRMED"

    # Fraud
    FRAUD_CASE_OPENED = "FRAUD_CASE_OPENED"
    FRAUD_ALERT_TRIGGERED = "FRAUD_ALERT_TRIGGERED"

    # Chargeback
    CHARGEBACK_OPENED = "CHARGEBACK_OPENED"
    CHARGEBACK_EVIDENCE_SUBMITTED = "CHARGEBACK_EVIDENCE_SUBMITTED"

    # Admin
    ADMIN_USER_ACTION = "ADMIN_USER_ACTION"
    ADMIN_MODERATION = "ADMIN_MODERATION"
    ADMIN_FEATURE_FLAG = "ADMIN_FEATURE_FLAG"

    # Support
    SUPPORT_TICKET_CREATED = "SUPPORT_TICKET_CREATED"
    SUPPORT_TICKET_RESOLVED = "SUPPORT_TICKET_RESOLVED"


class AuditLog(Base, TimestampMixin):
    __tablename__ = "audit_logs"

    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(), nullable=True, index=True)
    action: Mapped[AuditAction] = mapped_column(
        Enum(AuditAction, name="audit_action_enum", create_constraint=True),
        nullable=False,
        index=True,
    )
    resource_type: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    resource_id: Mapped[uuid.UUID | None] = mapped_column(UUID(), nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)

    __table_args__ = (
        Index("ix_audit_logs_action_created", "action", "created_at"),
        Index("ix_audit_logs_user_created", "user_id", "created_at"),
    )


async def audit(
    db: AsyncSession,
    *,
    action: AuditAction,
    user_id: uuid.UUID | None = None,
    resource_type: str | None = None,
    resource_id: uuid.UUID | None = None,
    detail: str | None = None,
    ip_address: str | None = None,
) -> AuditLog:
    """
    Record an audit event to the database and emit a structured log line.

    Call from any service after a significant action completes.
    """
    cid = correlation_id_var.get("-")
    entry = AuditLog(
        user_id=user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        detail=detail,
        ip_address=ip_address,
        correlation_id=cid if cid != "-" else None,
    )
    db.add(entry)

    logger.info(
        "AUDIT  action=%-30s user=%-36s resource=%s/%s  %s",
        action.value,
        str(user_id) if user_id else "-",
        resource_type or "-",
        str(resource_id)[:8] if resource_id else "-",
        detail or "",
    )
    return entry


async def get_audit_trail(
    db: AsyncSession,
    *,
    user_id: uuid.UUID | None = None,
    action: AuditAction | None = None,
    resource_type: str | None = None,
    page: int = 1,
    size: int = 50,
) -> tuple[list[AuditLog], int]:
    """Query audit logs with optional filters, newest first."""
    from sqlalchemy import func as sqlfunc

    base = select(AuditLog)
    count_q = select(sqlfunc.count()).select_from(AuditLog)

    if user_id:
        base = base.where(AuditLog.user_id == user_id)
        count_q = count_q.where(AuditLog.user_id == user_id)
    if action:
        base = base.where(AuditLog.action == action)
        count_q = count_q.where(AuditLog.action == action)
    if resource_type:
        base = base.where(AuditLog.resource_type == resource_type)
        count_q = count_q.where(AuditLog.resource_type == resource_type)

    total = (await db.execute(count_q)).scalar() or 0
    rows = (
        await db.execute(
            base.order_by(AuditLog.created_at.desc())
            .offset((page - 1) * size)
            .limit(size)
        )
    ).scalars().all()
    return list(rows), total
