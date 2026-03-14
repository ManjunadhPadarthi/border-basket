from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from shared.schemas.common import PaginatedResponse

from .models import (
    AdminActionType,
    AlertSeverity,
    AlertType,
    ContentType,
    ModerationStatus,
)


# ---------------------------------------------------------------------------
# Admin actions
# ---------------------------------------------------------------------------

class AdminActionResponse(BaseModel):
    id: UUID
    admin_id: UUID
    action_type: AdminActionType
    target_type: str
    target_id: UUID
    details: dict | None = None
    notes: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


AdminActionListResponse = PaginatedResponse[AdminActionResponse]


# ---------------------------------------------------------------------------
# User management
# ---------------------------------------------------------------------------

class UserManageRequest(BaseModel):
    action: str = Field(..., description="One of: suspend, ban, verify, unban")
    reason: str


class UserManageResponse(BaseModel):
    user_id: UUID
    action: str
    success: bool
    message: str


# ---------------------------------------------------------------------------
# Feature flags
# ---------------------------------------------------------------------------

class FeatureFlagResponse(BaseModel):
    id: UUID
    name: str
    description: str | None = None
    enabled: bool
    rollout_percentage: int
    conditions: dict | None = None
    changed_by: UUID | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class FeatureFlagCreateRequest(BaseModel):
    name: str = Field(..., max_length=100)
    description: str | None = None
    enabled: bool = False
    rollout_percentage: int = Field(0, ge=0, le=100)
    conditions: dict | None = None


class FeatureFlagUpdateRequest(BaseModel):
    enabled: bool | None = None
    rollout_percentage: int | None = Field(None, ge=0, le=100)
    conditions: dict | None = None


class FeatureFlagListResponse(BaseModel):
    items: list[FeatureFlagResponse]


# ---------------------------------------------------------------------------
# Moderation queue
# ---------------------------------------------------------------------------

class ModerationQueueResponse(BaseModel):
    id: UUID
    content_type: ContentType
    content_id: UUID
    user_id: UUID
    reason: str
    flagged_content: str | None = None
    status: ModerationStatus
    moderator_id: UUID | None = None
    moderated_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


ModerationQueueListResponse = PaginatedResponse[ModerationQueueResponse]


class ModerationDecisionRequest(BaseModel):
    approved: bool
    notes: str | None = None


# ---------------------------------------------------------------------------
# System alerts
# ---------------------------------------------------------------------------

class SystemAlertResponse(BaseModel):
    id: UUID
    alert_type: AlertType
    severity: AlertSeverity
    title: str
    description: str
    is_acknowledged: bool
    acknowledged_by: UUID | None = None
    acknowledged_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


SystemAlertListResponse = PaginatedResponse[SystemAlertResponse]


class SystemAlertCreateRequest(BaseModel):
    alert_type: AlertType
    severity: AlertSeverity = AlertSeverity.WARNING
    title: str = Field(..., max_length=255)
    description: str


# ---------------------------------------------------------------------------
# Dashboard overview
# ---------------------------------------------------------------------------

class AdminDashboardOverview(BaseModel):
    total_users: int
    active_users: int
    pending_kyc: int
    open_disputes: int
    pending_moderation: int
    active_agents: int
    open_chargebacks: int
    system_alerts_count: int
    feature_flags_enabled: int


# ---------------------------------------------------------------------------
# Financial report
# ---------------------------------------------------------------------------

class FinancialReport(BaseModel):
    period: str
    revenue_cents: int
    commissions_cents: int
    payouts_cents: int
    refunds_cents: int
    holds_cents: int
    gmv_cents: int
