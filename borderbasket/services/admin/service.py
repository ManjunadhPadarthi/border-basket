import hashlib
import logging
from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.audit import AuditAction, audit
from shared.events.kafka import get_producer
from shared.schemas.events import BaseEvent, FeatureFlagChangedEvent

from .models import (
    AdminAction,
    AdminActionType,
    AlertSeverity,
    AlertType,
    ContentType,
    FeatureFlag,
    ModerationQueue,
    ModerationStatus,
    SystemAlert,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Dashboard overview
# ---------------------------------------------------------------------------

async def get_dashboard_overview(db: AsyncSession) -> dict:
    from services.chargeback.models import ChargebackRecord, ChargebackStatus
    from services.delivery_agent.models import DeliveryAgent
    from services.dispute.models import Dispute, DisputeStatus
    from services.user.models import KYCStatus, User

    total_users = (
        await db.execute(select(func.count()).select_from(User))
    ).scalar() or 0

    active_users = (
        await db.execute(
            select(func.count()).select_from(User).where(User.is_active == True)  # noqa: E712
        )
    ).scalar() or 0

    pending_kyc = (
        await db.execute(
            select(func.count())
            .select_from(User)
            .where(User.kyc_status == KYCStatus.PENDING)
        )
    ).scalar() or 0

    open_disputes = (
        await db.execute(
            select(func.count())
            .select_from(Dispute)
            .where(
                Dispute.status.notin_([
                    DisputeStatus.RESOLVED,
                    DisputeStatus.APPEAL_RESOLVED,
                ])
            )
        )
    ).scalar() or 0

    pending_moderation = (
        await db.execute(
            select(func.count())
            .select_from(ModerationQueue)
            .where(ModerationQueue.status == ModerationStatus.PENDING)
        )
    ).scalar() or 0

    active_agents = (
        await db.execute(
            select(func.count())
            .select_from(DeliveryAgent)
            .where(DeliveryAgent.is_active == True)  # noqa: E712
        )
    ).scalar() or 0

    open_chargebacks = (
        await db.execute(
            select(func.count())
            .select_from(ChargebackRecord)
            .where(ChargebackRecord.status == ChargebackStatus.OPENED)
        )
    ).scalar() or 0

    system_alerts_count = (
        await db.execute(
            select(func.count())
            .select_from(SystemAlert)
            .where(SystemAlert.is_acknowledged == False)  # noqa: E712
        )
    ).scalar() or 0

    feature_flags_enabled = (
        await db.execute(
            select(func.count())
            .select_from(FeatureFlag)
            .where(FeatureFlag.enabled == True)  # noqa: E712
        )
    ).scalar() or 0

    return {
        "total_users": total_users,
        "active_users": active_users,
        "pending_kyc": pending_kyc,
        "open_disputes": open_disputes,
        "pending_moderation": pending_moderation,
        "active_agents": active_agents,
        "open_chargebacks": open_chargebacks,
        "system_alerts_count": system_alerts_count,
        "feature_flags_enabled": feature_flags_enabled,
    }


# ---------------------------------------------------------------------------
# User management
# ---------------------------------------------------------------------------

async def manage_user(
    db: AsyncSession,
    admin_id: UUID,
    user_id: UUID,
    action: str,
    reason: str,
) -> dict:
    from services.user.models import User

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found."
        )

    action_lower = action.lower()
    action_map = {
        "suspend": AdminActionType.USER_SUSPEND,
        "ban": AdminActionType.USER_BAN,
        "verify": AdminActionType.USER_VERIFY,
        "unban": AdminActionType.USER_SUSPEND,
    }
    action_type = action_map.get(action_lower)
    if action_type is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid action: {action}. Must be one of: suspend, ban, verify, unban.",
        )

    if action_lower == "suspend":
        user.is_active = False
    elif action_lower == "ban":
        user.is_active = False
    elif action_lower == "verify":
        from services.user.models import KYCStatus
        user.kyc_status = KYCStatus.APPROVED
    elif action_lower == "unban":
        user.is_active = True

    log = AdminAction(
        admin_id=admin_id,
        action_type=action_type,
        target_type="user",
        target_id=user_id,
        details={"action": action_lower},
        notes=reason,
    )
    db.add(log)
    await db.flush()

    await audit(
        db,
        action=AuditAction.ADMIN_USER_ACTION,
        user_id=admin_id,
        resource_type="user",
        resource_id=user_id,
        detail=f"action={action_lower}",
    )

    return {
        "user_id": user_id,
        "action": action_lower,
        "success": True,
        "message": f"User {action_lower} successful.",
    }


# ---------------------------------------------------------------------------
# Admin action audit log
# ---------------------------------------------------------------------------

async def list_admin_actions(
    db: AsyncSession,
    page: int = 1,
    size: int = 20,
    action_type_filter: AdminActionType | None = None,
) -> tuple[list[AdminAction], int]:
    base = select(AdminAction)
    count_base = select(func.count()).select_from(AdminAction)

    if action_type_filter is not None:
        base = base.where(AdminAction.action_type == action_type_filter)
        count_base = count_base.where(AdminAction.action_type == action_type_filter)

    total = (await db.execute(count_base)).scalar() or 0
    offset = (page - 1) * size
    rows = (
        await db.execute(
            base.order_by(AdminAction.created_at.desc()).offset(offset).limit(size)
        )
    ).scalars().all()
    return list(rows), total


# ---------------------------------------------------------------------------
# KYC queue
# ---------------------------------------------------------------------------

async def get_kyc_queue(
    db: AsyncSession, page: int = 1, size: int = 20
) -> tuple[list, int]:
    from services.user.models import KYCStatus, User

    base = select(User).where(User.kyc_status == KYCStatus.PENDING)
    count_base = (
        select(func.count()).select_from(User).where(User.kyc_status == KYCStatus.PENDING)
    )

    total = (await db.execute(count_base)).scalar() or 0
    offset = (page - 1) * size
    rows = (
        await db.execute(
            base.order_by(User.created_at.asc()).offset(offset).limit(size)
        )
    ).scalars().all()
    return list(rows), total


async def approve_kyc(db: AsyncSession, admin_id: UUID, user_id: UUID) -> dict:
    from services.user.models import KYCStatus, User

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found."
        )

    user.kyc_status = KYCStatus.APPROVED
    log = AdminAction(
        admin_id=admin_id,
        action_type=AdminActionType.KYC_APPROVE,
        target_type="user",
        target_id=user_id,
        notes="KYC approved by admin.",
    )
    db.add(log)
    await db.flush()
    return {"user_id": user_id, "kyc_status": "APPROVED"}


async def reject_kyc(
    db: AsyncSession, admin_id: UUID, user_id: UUID, reason: str
) -> dict:
    from services.user.models import KYCStatus, User

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found."
        )

    user.kyc_status = KYCStatus.REJECTED
    log = AdminAction(
        admin_id=admin_id,
        action_type=AdminActionType.KYC_REJECT,
        target_type="user",
        target_id=user_id,
        notes=reason,
    )
    db.add(log)
    await db.flush()
    return {"user_id": user_id, "kyc_status": "REJECTED"}


# ---------------------------------------------------------------------------
# Feature flags
# ---------------------------------------------------------------------------

async def create_feature_flag(
    db: AsyncSession, payload, admin_id: UUID
) -> FeatureFlag:
    flag = FeatureFlag(
        name=payload.name,
        description=payload.description,
        enabled=payload.enabled,
        rollout_percentage=payload.rollout_percentage,
        conditions=payload.conditions,
        changed_by=admin_id,
    )
    db.add(flag)
    await db.flush()
    return flag


async def update_feature_flag(
    db: AsyncSession, flag_id: UUID, payload, admin_id: UUID
) -> FeatureFlag:
    result = await db.execute(select(FeatureFlag).where(FeatureFlag.id == flag_id))
    flag = result.scalar_one_or_none()
    if flag is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Feature flag not found."
        )

    if payload.enabled is not None:
        flag.enabled = payload.enabled
    if payload.rollout_percentage is not None:
        flag.rollout_percentage = payload.rollout_percentage
    if payload.conditions is not None:
        flag.conditions = payload.conditions
    flag.changed_by = admin_id
    await db.flush()

    try:
        producer = await get_producer()
        await producer.publish(
            "admin.events",
            FeatureFlagChangedEvent(
                timestamp=datetime.now(timezone.utc),
                flag_name=flag.name,
                enabled=flag.enabled,
                changed_by=admin_id,
            ),
        )
    except Exception:
        logger.exception("Failed to publish feature flag changed event")

    await audit(
        db,
        action=AuditAction.ADMIN_FEATURE_FLAG,
        user_id=admin_id,
        resource_type="feature_flag",
        resource_id=flag.id,
        detail=f"flag={flag.name}, enabled={flag.enabled}",
    )
    return flag


async def list_feature_flags(db: AsyncSession) -> list[FeatureFlag]:
    result = await db.execute(
        select(FeatureFlag).order_by(FeatureFlag.name.asc())
    )
    return list(result.scalars().all())


async def check_feature_flag(
    db: AsyncSession, flag_name: str, user_context: dict | None = None
) -> dict:
    result = await db.execute(
        select(FeatureFlag).where(FeatureFlag.name == flag_name)
    )
    flag = result.scalar_one_or_none()
    if flag is None:
        return {"enabled": False, "reason": "flag_not_found"}

    if not flag.enabled:
        return {"enabled": False, "reason": "flag_disabled"}

    if flag.rollout_percentage < 100 and user_context:
        user_id = user_context.get("user_id", "")
        hash_val = int(hashlib.md5(f"{flag.name}:{user_id}".encode()).hexdigest(), 16)
        bucket = hash_val % 100
        if bucket >= flag.rollout_percentage:
            return {"enabled": False, "reason": "outside_rollout"}

    if flag.conditions and user_context:
        country = user_context.get("country")
        allowed_countries = flag.conditions.get("countries")
        if allowed_countries and country and country not in allowed_countries:
            return {"enabled": False, "reason": "country_excluded"}

        trust_tier = user_context.get("trust_tier")
        allowed_tiers = flag.conditions.get("trust_tiers")
        if allowed_tiers and trust_tier and trust_tier not in allowed_tiers:
            return {"enabled": False, "reason": "trust_tier_excluded"}

    return {"enabled": True, "reason": "active"}


# ---------------------------------------------------------------------------
# Moderation queue
# ---------------------------------------------------------------------------

async def list_moderation_queue(
    db: AsyncSession,
    page: int = 1,
    size: int = 20,
    status_filter: ModerationStatus | None = None,
) -> tuple[list[ModerationQueue], int]:
    base = select(ModerationQueue)
    count_base = select(func.count()).select_from(ModerationQueue)

    if status_filter is not None:
        base = base.where(ModerationQueue.status == status_filter)
        count_base = count_base.where(ModerationQueue.status == status_filter)

    total = (await db.execute(count_base)).scalar() or 0
    offset = (page - 1) * size
    rows = (
        await db.execute(
            base.order_by(ModerationQueue.created_at.asc()).offset(offset).limit(size)
        )
    ).scalars().all()
    return list(rows), total


async def moderate_content(
    db: AsyncSession,
    queue_id: UUID,
    admin_id: UUID,
    approved: bool,
    notes: str | None = None,
) -> ModerationQueue:
    result = await db.execute(
        select(ModerationQueue).where(ModerationQueue.id == queue_id)
    )
    item = result.scalar_one_or_none()
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Moderation queue item not found.",
        )

    now = datetime.now(timezone.utc)
    item.status = ModerationStatus.APPROVED if approved else ModerationStatus.REJECTED
    item.moderator_id = admin_id
    item.moderated_at = now

    log = AdminAction(
        admin_id=admin_id,
        action_type=AdminActionType.CONTENT_MODERATE,
        target_type=item.content_type.value,
        target_id=item.content_id,
        details={"approved": approved, "queue_id": str(queue_id)},
        notes=notes,
    )
    db.add(log)
    await db.flush()

    decision = "approved" if approved else "rejected"
    await audit(
        db,
        action=AuditAction.ADMIN_MODERATION,
        user_id=admin_id,
        resource_type=item.content_type.value,
        resource_id=item.content_id,
        detail=f"decision={decision}",
    )
    return item


# ---------------------------------------------------------------------------
# System alerts
# ---------------------------------------------------------------------------

async def list_system_alerts(
    db: AsyncSession,
    page: int = 1,
    size: int = 20,
    acknowledged_filter: bool | None = None,
) -> tuple[list[SystemAlert], int]:
    base = select(SystemAlert)
    count_base = select(func.count()).select_from(SystemAlert)

    if acknowledged_filter is not None:
        base = base.where(SystemAlert.is_acknowledged == acknowledged_filter)
        count_base = count_base.where(
            SystemAlert.is_acknowledged == acknowledged_filter
        )

    total = (await db.execute(count_base)).scalar() or 0
    offset = (page - 1) * size
    rows = (
        await db.execute(
            base.order_by(SystemAlert.created_at.desc()).offset(offset).limit(size)
        )
    ).scalars().all()
    return list(rows), total


async def acknowledge_alert(
    db: AsyncSession, alert_id: UUID, admin_id: UUID
) -> SystemAlert:
    result = await db.execute(
        select(SystemAlert).where(SystemAlert.id == alert_id)
    )
    alert = result.scalar_one_or_none()
    if alert is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="System alert not found."
        )

    alert.is_acknowledged = True
    alert.acknowledged_by = admin_id
    alert.acknowledged_at = datetime.now(timezone.utc)
    await db.flush()
    return alert


async def create_system_alert(
    db: AsyncSession,
    alert_type: AlertType,
    severity: AlertSeverity,
    title: str,
    description: str,
) -> SystemAlert:
    alert = SystemAlert(
        alert_type=alert_type,
        severity=severity,
        title=title,
        description=description,
    )
    db.add(alert)
    await db.flush()
    return alert


# ---------------------------------------------------------------------------
# Financial report
# ---------------------------------------------------------------------------

async def get_financial_report(
    db: AsyncSession, period_start: datetime, period_end: datetime
) -> dict:
    from services.chargeback.models import PayoutHold
    from services.escrow.models import EscrowAccount, EscrowStatus, Transaction, TransactionType

    revenue_q = select(func.coalesce(func.sum(Transaction.amount_cents), 0)).where(
        Transaction.type == TransactionType.COMMISSION,
        Transaction.created_at >= period_start,
        Transaction.created_at <= period_end,
    )
    revenue_cents = (await db.execute(revenue_q)).scalar() or 0

    commissions_q = select(
        func.coalesce(func.sum(EscrowAccount.platform_fee_cents), 0)
    ).where(
        EscrowAccount.status == EscrowStatus.RELEASED,
        EscrowAccount.created_at >= period_start,
        EscrowAccount.created_at <= period_end,
    )
    commissions_cents = (await db.execute(commissions_q)).scalar() or 0

    payouts_q = select(func.coalesce(func.sum(Transaction.amount_cents), 0)).where(
        Transaction.type == TransactionType.RELEASE,
        Transaction.created_at >= period_start,
        Transaction.created_at <= period_end,
    )
    payouts_cents = (await db.execute(payouts_q)).scalar() or 0

    refunds_q = select(func.coalesce(func.sum(Transaction.amount_cents), 0)).where(
        Transaction.type == TransactionType.REFUND,
        Transaction.created_at >= period_start,
        Transaction.created_at <= period_end,
    )
    refunds_cents = (await db.execute(refunds_q)).scalar() or 0

    holds_q = select(func.coalesce(func.sum(PayoutHold.amount_cents), 0)).where(
        PayoutHold.released == False,  # noqa: E712
        PayoutHold.created_at >= period_start,
        PayoutHold.created_at <= period_end,
    )
    holds_cents = (await db.execute(holds_q)).scalar() or 0

    gmv_q = select(
        func.coalesce(func.sum(EscrowAccount.total_amount_cents), 0)
    ).where(
        EscrowAccount.created_at >= period_start,
        EscrowAccount.created_at <= period_end,
    )
    gmv_cents = (await db.execute(gmv_q)).scalar() or 0

    period_str = f"{period_start.date().isoformat()} to {period_end.date().isoformat()}"
    return {
        "period": period_str,
        "revenue_cents": revenue_cents,
        "commissions_cents": commissions_cents,
        "payouts_cents": payouts_cents,
        "refunds_cents": refunds_cents,
        "holds_cents": holds_cents,
        "gmv_cents": gmv_cents,
    }
