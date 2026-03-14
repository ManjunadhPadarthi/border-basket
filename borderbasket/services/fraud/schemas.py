from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from shared.schemas.common import PaginatedResponse

from .models import AMLStatus, FraudCaseStatus, FraudCaseType, FraudSeverity


# ---------------------------------------------------------------------------
# Device fingerprint
# ---------------------------------------------------------------------------

class DeviceFingerprintRequest(BaseModel):
    fingerprint_hash: str
    user_agent: str | None = None
    platform: str | None = None
    screen_resolution: str | None = None
    timezone: str | None = None
    language: str | None = None
    role_used: str = Field(pattern="^(TRAVELER|REQUESTER|AGENT)$")


class DeviceFingerprintResponse(BaseModel):
    id: UUID
    user_id: UUID
    fingerprint_hash: str
    user_agent: str | None = None
    platform: str | None = None
    screen_resolution: str | None = None
    timezone: str | None = None
    language: str | None = None
    last_seen_at: datetime
    role_used: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class DeviceRoleSeparationResponse(BaseModel):
    fingerprint_hash: str
    roles_found: list[str]
    user_ids: list[UUID]
    is_violating: bool


# ---------------------------------------------------------------------------
# IP log
# ---------------------------------------------------------------------------

class IPLogRequest(BaseModel):
    ip_address: str
    country: str | None = None
    city: str | None = None
    is_vpn: bool = False
    is_proxy: bool = False
    action: str


class IPLogResponse(BaseModel):
    id: UUID
    user_id: UUID
    ip_address: str
    country: str | None = None
    city: str | None = None
    is_vpn: bool
    is_proxy: bool
    action: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class IPAnomalyResponse(BaseModel):
    user_id: UUID
    is_anomalous: bool
    usual_countries: list[str]
    current_countries: list[str]
    vpn_usage_detected: bool
    anomalies: list[str]


# ---------------------------------------------------------------------------
# Velocity
# ---------------------------------------------------------------------------

class VelocityCheckRequest(BaseModel):
    action_type: str
    window_minutes: int = Field(60, ge=1)
    max_count: int = Field(10, ge=1)


class VelocityCheckResponse(BaseModel):
    user_id: UUID
    action_type: str
    window_minutes: int
    current_count: int
    max_count: int
    exceeded: bool


# ---------------------------------------------------------------------------
# AML screening
# ---------------------------------------------------------------------------

class AMLScreenRequest(BaseModel):
    transaction_id: UUID
    amount_cents: int = Field(gt=0)
    currency: str = "USD"


class AMLScreenResponse(BaseModel):
    id: UUID
    user_id: UUID
    transaction_id: UUID
    amount_cents: int
    currency: str
    screening_status: AMLStatus
    risk_indicators: dict | None = None
    reviewed_by: UUID | None = None
    reviewed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Fraud case
# ---------------------------------------------------------------------------

class FraudCaseCreateRequest(BaseModel):
    user_id: UUID
    case_type: FraudCaseType
    severity: FraudSeverity = FraudSeverity.MEDIUM
    evidence: dict


class FraudCaseUpdateRequest(BaseModel):
    status: FraudCaseStatus | None = None
    notes: str | None = None
    investigator_id: UUID | None = None


class FraudCaseResponse(BaseModel):
    id: UUID
    user_id: UUID
    case_type: FraudCaseType
    severity: FraudSeverity
    status: FraudCaseStatus
    evidence: dict
    auto_action_taken: str | None = None
    investigator_id: UUID | None = None
    notes: str | None = None
    resolved_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


FraudCaseListResponse = PaginatedResponse[FraudCaseResponse]


# ---------------------------------------------------------------------------
# Risk assessment
# ---------------------------------------------------------------------------

class FraudRiskAssessment(BaseModel):
    user_id: UUID
    overall_risk: float = Field(ge=0.0, le=100.0)
    risk_factors: list[dict]
    recommended_action: str


# ---------------------------------------------------------------------------
# Collusion & account takeover
# ---------------------------------------------------------------------------

class CollusionCheckResponse(BaseModel):
    user_id: UUID
    is_colluding: bool
    shared_devices: list[dict]
    shared_ips: list[dict]
    shared_payment_methods: list[dict]


class AccountTakeoverCheckResponse(BaseModel):
    user_id: UUID
    is_suspicious: bool
    anomalies: list[str]


# ---------------------------------------------------------------------------
# User risk history
# ---------------------------------------------------------------------------

class UserRiskHistoryResponse(BaseModel):
    user_id: UUID
    device_fingerprints: list[DeviceFingerprintResponse]
    ip_logs: list[IPLogResponse]
    aml_screenings: list[AMLScreenResponse]
    fraud_cases: list[FraudCaseResponse]
