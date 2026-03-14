from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from shared.schemas.common import PaginatedResponse

from .models import ClaimStatus, PolicyStatus, PolicyType


class PolicyCreateRequest(BaseModel):
    transaction_id: UUID
    item_value_cents: int = Field(gt=0)
    route_origin: str = Field(min_length=1, max_length=255)
    route_destination: str = Field(min_length=1, max_length=255)
    policy_type: PolicyType = PolicyType.BASIC


class PolicyResponse(BaseModel):
    id: UUID
    transaction_id: UUID
    user_id: UUID
    policy_type: PolicyType
    item_value_cents: int
    premium_cents: int
    coverage_amount_cents: int
    route_risk_factor: float
    trust_tier_discount: float
    status: PolicyStatus
    provider: str
    expires_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


PolicyListResponse = PaginatedResponse[PolicyResponse]


class ClaimCreateRequest(BaseModel):
    policy_id: UUID
    reason: str = Field(min_length=1)
    amount_requested_cents: int = Field(gt=0)


class ClaimResponse(BaseModel):
    id: UUID
    policy_id: UUID
    dispute_id: UUID | None = None
    claimant_id: UUID
    reason: str
    amount_requested_cents: int
    amount_approved_cents: int | None = None
    status: ClaimStatus
    evidence_keys: list | None = None
    reviewer_notes: str | None = None
    reviewed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


ClaimListResponse = PaginatedResponse[ClaimResponse]


class PremiumEstimateRequest(BaseModel):
    item_value_cents: int = Field(gt=0)
    route_origin: str = Field(min_length=1, max_length=255)
    route_destination: str = Field(min_length=1, max_length=255)
    trust_tier: str = "NEW"


class PremiumEstimateResponse(BaseModel):
    base_rate: float
    route_multiplier: float
    trust_discount: float
    premium_cents: int
    coverage_cents: int
