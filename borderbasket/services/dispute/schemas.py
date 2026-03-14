from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from shared.schemas.common import PaginatedResponse

from .models import (
    DisputeEvidenceType,
    DisputeReason,
    DisputeResolution,
    DisputeStatus,
)


class DisputeCreateRequest(BaseModel):
    transaction_id: UUID
    against_id: UUID
    reason: DisputeReason
    description: str = Field(min_length=10, max_length=5000)


class DisputeResponse(BaseModel):
    id: UUID
    transaction_id: UUID
    filed_by_id: UUID
    against_id: UUID
    reason: DisputeReason
    description: str
    status: DisputeStatus
    resolution: DisputeResolution | None = None
    refund_amount_cents: int | None = None
    evidence_deadline: datetime
    resolved_at: datetime | None = None
    resolved_by: str | None = None
    appeal_reason: str | None = None
    appeal_deadline: datetime | None = None
    created_at: datetime
    updated_at: datetime
    evidence_count: int = 0
    filed_by_name: str = ""
    against_name: str = ""

    model_config = {"from_attributes": True}


DisputeListResponse = PaginatedResponse[DisputeResponse]


class EvidenceSubmitRequest(BaseModel):
    evidence_type: DisputeEvidenceType
    content: str | None = Field(default=None, max_length=10000)


class EvidenceResponse(BaseModel):
    id: UUID
    dispute_id: UUID
    submitted_by_id: UUID
    evidence_type: DisputeEvidenceType
    s3_key: str | None = None
    content: str | None = None
    is_auto_collected: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ResolutionRequest(BaseModel):
    resolution: DisputeResolution
    refund_amount_cents: int | None = Field(default=None, ge=0)
    reason: str = Field(min_length=1, max_length=5000)


class AppealRequest(BaseModel):
    reason: str = Field(min_length=10, max_length=5000)
