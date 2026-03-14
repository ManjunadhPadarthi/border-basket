import enum
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from shared.schemas.common import PaginatedResponse
from services.delivery_agent.models import (
    AgentKYCStatus,
    AssignmentStatus,
    AuctionStatus,
    BackgroundCheckStatus,
    HandoffMode,
)


# ── Agent ────────────────────────────────────────────────────────────────


class AgentRegisterRequest(BaseModel):
    vehicle_type: str | None = Field(None, max_length=100)
    current_city: str | None = Field(None, max_length=255)


class AgentResponse(BaseModel):
    id: UUID
    user_id: UUID
    government_id_key: str | None
    selfie_key: str | None
    driving_licence_key: str | None
    vehicle_registration_key: str | None
    vehicle_type: str | None
    insurance_key: str | None
    background_check_status: BackgroundCheckStatus
    training_completed: bool
    kyc_status: AgentKYCStatus
    is_available: bool
    is_active: bool
    average_rating: float
    total_deliveries: int
    current_city: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


AgentListResponse = PaginatedResponse[AgentResponse]


# ── Assignment ───────────────────────────────────────────────────────────


class AssignmentCreateRequest(BaseModel):
    transaction_id: UUID
    trip_id: UUID
    handoff_mode: HandoffMode = HandoffMode.AIRPORT


class AssignmentResponse(BaseModel):
    id: UUID
    agent_id: UUID
    transaction_id: UUID
    trip_id: UUID
    handoff_mode: HandoffMode
    status: AssignmentStatus
    otp_expires_at: datetime | None
    otp_attempts: int
    traveler_handoff_at: datetime | None
    delivery_confirmed_at: datetime | None
    address_revealed_at: datetime | None
    agent_name: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


AssignmentListResponse = PaginatedResponse[AssignmentResponse]


class OTPVerifyRequest(BaseModel):
    otp_code: str = Field(..., min_length=8, max_length=8)


class OTPResponse(BaseModel):
    otp_code: str
    expires_at: datetime


# ── Inspection ───────────────────────────────────────────────────────────


class InspectionRequest(BaseModel):
    identity_check: bool = False
    brand_check: bool = False
    condition_check: bool = False
    quantity_check: bool = False
    packaging_check: bool = False
    value_check: bool = False
    accepted: bool
    rejection_reason: str | None = None
    notes: str | None = None


class InspectionResponse(BaseModel):
    id: UUID
    assignment_id: UUID
    agent_id: UUID
    photo_keys: list[str] | None
    identity_check: bool
    brand_check: bool
    condition_check: bool
    quantity_check: bool
    packaging_check: bool
    value_check: bool
    accepted: bool
    rejection_reason: str | None
    notes: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ── Rejection / Auction ─────────────────────────────────────────────────


class RejectionOption(str, enum.Enum):
    AUCTION = "AUCTION"
    REINSPECT = "REINSPECT"
    DISPUTE = "DISPUTE"
    RENEGOTIATE = "RENEGOTIATE"


class RejectionHandleRequest(BaseModel):
    option: RejectionOption


class AuctionCreateRequest(BaseModel):
    item_description: str
    starting_price_cents: int = Field(..., gt=0)


class AuctionBidRequest(BaseModel):
    bid_cents: int = Field(..., gt=0)


class AuctionResponse(BaseModel):
    id: UUID
    assignment_id: UUID
    item_description: str
    starting_price_cents: int
    current_bid_cents: int | None
    highest_bidder_id: UUID | None
    status: AuctionStatus
    expires_at: datetime
    photo_keys: list[str] | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ── Availability ─────────────────────────────────────────────────────────


class AvailabilityUpdate(BaseModel):
    is_available: bool
