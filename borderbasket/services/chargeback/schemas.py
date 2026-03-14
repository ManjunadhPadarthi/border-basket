from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from shared.schemas.common import PaginatedResponse

from .models import ChargebackStatus, FraudFlagType, HoldTier


# ---------------------------------------------------------------------------
# Chargeback
# ---------------------------------------------------------------------------

class ChargebackCreateRequest(BaseModel):
    transaction_id: UUID
    stripe_dispute_id: str | None = None
    amount_cents: int = Field(gt=0)
    reason_code: str
    reason_description: str | None = None


class ChargebackResponse(BaseModel):
    id: UUID
    transaction_id: UUID
    stripe_dispute_id: str | None = None
    amount_cents: int
    currency: str
    reason_code: str
    reason_description: str | None = None
    status: ChargebackStatus
    evidence_bundle_key: str | None = None
    auto_submitted: bool
    opened_at: datetime
    resolved_at: datetime | None = None
    user_id: UUID
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


ChargebackListResponse = PaginatedResponse[ChargebackResponse]


# ---------------------------------------------------------------------------
# Evidence bundle
# ---------------------------------------------------------------------------

class EvidenceBundleResponse(BaseModel):
    id: UUID
    chargeback_id: UUID
    transaction_id: UUID
    kyc_evidence: dict | None = None
    payment_evidence: dict | None = None
    delivery_evidence: dict | None = None
    handoff_evidence: dict | None = None
    photo_evidence: dict | None = None
    receipt_evidence: dict | None = None
    chat_evidence: dict | None = None
    tos_acceptance: dict | None = None
    pdf_key: str | None = None
    generated_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Payout hold
# ---------------------------------------------------------------------------

class PayoutHoldCreateRequest(BaseModel):
    transaction_id: UUID
    user_id: UUID
    amount_cents: int = Field(gt=0)
    trust_tier: HoldTier


class PayoutHoldResponse(BaseModel):
    id: UUID
    transaction_id: UUID
    user_id: UUID
    amount_cents: int
    hold_tier: HoldTier
    hold_days: int
    release_at: datetime
    released: bool
    frozen: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


PayoutHoldListResponse = PaginatedResponse[PayoutHoldResponse]


# ---------------------------------------------------------------------------
# Fraud flags
# ---------------------------------------------------------------------------

class FraudFlagResponse(BaseModel):
    id: UUID
    user_id: UUID
    flag_type: FraudFlagType
    details: dict
    auto_action: str | None = None
    resolved: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


FraudFlagListResponse = PaginatedResponse[FraudFlagResponse]


# ---------------------------------------------------------------------------
# Pre-payment check (Layer 1)
# ---------------------------------------------------------------------------

class PrePaymentCheckRequest(BaseModel):
    user_id: UUID
    amount_cents: int = Field(gt=0)
    ip_address: str
    device_fingerprint: str
    card_bin: str = Field(min_length=6, max_length=8)


class PrePaymentCheckResponse(BaseModel):
    allowed: bool
    risk_score: float = Field(ge=0.0, le=100.0)
    flags: list[str]


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

class DashboardStats(BaseModel):
    total_chargebacks: int
    win_rate: float
    chargeback_rate: float
    by_country: dict[str, int]
    by_value_tier: dict[str, int]
