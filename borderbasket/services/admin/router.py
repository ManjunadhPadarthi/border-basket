import math
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from services.user.dependencies import get_current_user
from services.user.models import User
from shared.database import get_db

from . import service
from .models import AdminActionType, ModerationStatus
from .schemas import (
    AdminActionListResponse,
    AdminActionResponse,
    AdminDashboardOverview,
    FeatureFlagCreateRequest,
    FeatureFlagListResponse,
    FeatureFlagResponse,
    FeatureFlagUpdateRequest,
    FinancialReport,
    ModerationDecisionRequest,
    ModerationQueueListResponse,
    ModerationQueueResponse,
    SystemAlertCreateRequest,
    SystemAlertListResponse,
    SystemAlertResponse,
    UserManageRequest,
    UserManageResponse,
)

router = APIRouter()


# ---------------------------------------------------------------------------
# Dashboard overview
# ---------------------------------------------------------------------------

@router.get("/overview", response_model=AdminDashboardOverview)
async def dashboard_overview(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.get_dashboard_overview(db)


# ---------------------------------------------------------------------------
# User management
# ---------------------------------------------------------------------------

@router.post("/users/{user_id}/manage", response_model=UserManageResponse)
async def manage_user(
    user_id: UUID,
    payload: UserManageRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.manage_user(
        db, admin_id=current_user.id, user_id=user_id,
        action=payload.action, reason=payload.reason,
    )


# ---------------------------------------------------------------------------
# Admin actions audit log
# ---------------------------------------------------------------------------

@router.get("/actions", response_model=AdminActionListResponse)
async def list_admin_actions(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    action_type: AdminActionType | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = await service.list_admin_actions(db, page, size, action_type)
    return AdminActionListResponse(
        items=[AdminActionResponse.model_validate(i) for i in items],
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


# ---------------------------------------------------------------------------
# KYC queue
# ---------------------------------------------------------------------------

@router.get("/kyc-queue")
async def kyc_queue(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = await service.get_kyc_queue(db, page, size)
    return {
        "items": [
            {
                "id": str(u.id),
                "email": u.email,
                "full_name": u.full_name,
                "kyc_status": u.kyc_status.value,
                "created_at": u.created_at.isoformat(),
            }
            for u in items
        ],
        "total": total,
        "page": page,
        "size": size,
        "pages": math.ceil(total / size) if total else 0,
    }


@router.post("/kyc/{user_id}/approve")
async def approve_kyc(
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.approve_kyc(db, admin_id=current_user.id, user_id=user_id)


@router.post("/kyc/{user_id}/reject")
async def reject_kyc(
    user_id: UUID,
    reason: str = Query(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.reject_kyc(
        db, admin_id=current_user.id, user_id=user_id, reason=reason,
    )


# ---------------------------------------------------------------------------
# Feature flags
# ---------------------------------------------------------------------------

@router.post("/feature-flags", response_model=FeatureFlagResponse, status_code=201)
async def create_feature_flag(
    payload: FeatureFlagCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.create_feature_flag(db, payload, admin_id=current_user.id)


@router.get("/feature-flags", response_model=FeatureFlagListResponse)
async def list_feature_flags(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items = await service.list_feature_flags(db)
    return FeatureFlagListResponse(
        items=[FeatureFlagResponse.model_validate(f) for f in items],
    )


@router.put("/feature-flags/{flag_id}", response_model=FeatureFlagResponse)
async def update_feature_flag(
    flag_id: UUID,
    payload: FeatureFlagUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.update_feature_flag(
        db, flag_id, payload, admin_id=current_user.id,
    )


@router.get("/feature-flags/{flag_name}/check")
async def check_feature_flag(
    flag_name: str,
    user_id: str | None = Query(None),
    country: str | None = Query(None),
    trust_tier: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    user_context: dict | None = None
    if user_id or country or trust_tier:
        user_context = {}
        if user_id:
            user_context["user_id"] = user_id
        if country:
            user_context["country"] = country
        if trust_tier:
            user_context["trust_tier"] = trust_tier
    return await service.check_feature_flag(db, flag_name, user_context)


# ---------------------------------------------------------------------------
# Moderation queue
# ---------------------------------------------------------------------------

@router.get("/moderation-queue", response_model=ModerationQueueListResponse)
async def list_moderation_queue(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    status: ModerationStatus | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = await service.list_moderation_queue(db, page, size, status)
    return ModerationQueueListResponse(
        items=[ModerationQueueResponse.model_validate(i) for i in items],
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


@router.post("/moderation/{queue_id}/decide", response_model=ModerationQueueResponse)
async def moderate_content(
    queue_id: UUID,
    payload: ModerationDecisionRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.moderate_content(
        db, queue_id, admin_id=current_user.id,
        approved=payload.approved, notes=payload.notes,
    )


# ---------------------------------------------------------------------------
# System alerts
# ---------------------------------------------------------------------------

@router.get("/alerts", response_model=SystemAlertListResponse)
async def list_system_alerts(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    acknowledged: bool | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = await service.list_system_alerts(db, page, size, acknowledged)
    return SystemAlertListResponse(
        items=[SystemAlertResponse.model_validate(i) for i in items],
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


@router.post("/alerts/{alert_id}/acknowledge", response_model=SystemAlertResponse)
async def acknowledge_alert(
    alert_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.acknowledge_alert(db, alert_id, admin_id=current_user.id)


@router.post("/alerts", response_model=SystemAlertResponse, status_code=201)
async def create_alert(
    payload: SystemAlertCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.create_system_alert(
        db,
        alert_type=payload.alert_type,
        severity=payload.severity,
        title=payload.title,
        description=payload.description,
    )


# ---------------------------------------------------------------------------
# Financial report
# ---------------------------------------------------------------------------

@router.get("/financial-report", response_model=FinancialReport)
async def financial_report(
    start: datetime = Query(...),
    end: datetime = Query(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.get_financial_report(db, start, end)


# ---------------------------------------------------------------------------
# Full audit trail (all user + admin actions)
# ---------------------------------------------------------------------------

@router.get("/audit-logs")
async def list_audit_logs(
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    user_id: UUID | None = Query(None),
    action: str | None = Query(None),
    resource_type: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from shared.audit import AuditAction, get_audit_trail

    action_enum = None
    if action:
        try:
            action_enum = AuditAction(action)
        except ValueError:
            pass

    items, total = await get_audit_trail(
        db,
        user_id=user_id,
        action=action_enum,
        resource_type=resource_type,
        page=page,
        size=size,
    )
    return {
        "items": [
            {
                "id": str(i.id),
                "user_id": str(i.user_id) if i.user_id else None,
                "action": i.action.value,
                "resource_type": i.resource_type,
                "resource_id": str(i.resource_id) if i.resource_id else None,
                "detail": i.detail,
                "ip_address": i.ip_address,
                "correlation_id": i.correlation_id,
                "created_at": i.created_at.isoformat() if i.created_at else None,
            }
            for i in items
        ],
        "total": total,
        "page": page,
        "size": size,
        "pages": math.ceil(total / size) if total else 0,
    }
