from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from services.request.models import MatchStatus, NegotiationStatus, RequestStatus


class RequestCreateInput(BaseModel):
    item_name: str = Field(..., min_length=1, max_length=255)
    item_description: str = Field(..., min_length=1)
    estimated_value_cents: int = Field(..., gt=0)
    estimated_weight_kg: float | None = Field(None, gt=0)
    destination_address: str = Field(..., min_length=1)
    max_budget_cents: int = Field(..., gt=0)


class PhotoResponse(BaseModel):
    id: UUID
    s3_key: str
    filename: str
    created_at: datetime

    model_config = {"from_attributes": True}


class RequestResponse(BaseModel):
    id: UUID
    requester_id: UUID
    requester_name: str
    item_name: str
    item_description: str | None
    estimated_value_cents: int
    estimated_weight_kg: float | None
    destination_address: str
    max_budget_cents: int
    status: RequestStatus
    matched_trip_id: UUID | None
    matched_traveler_id: UUID | None
    photo_count: int
    match_count: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class TripSummary(BaseModel):
    trip_id: UUID
    traveler_id: UUID
    origin_city: str
    destination_city: str
    travel_date: datetime
    available_capacity_kg: float

    model_config = {"from_attributes": True}


class MatchResponse(BaseModel):
    id: UUID
    request_id: UUID
    trip: TripSummary
    score: float
    delivery_fee_cents: int | None
    status: MatchStatus
    created_at: datetime

    model_config = {"from_attributes": True}


class NegotiationCreateInput(BaseModel):
    match_id: UUID
    delivery_fee_cents: int = Field(..., gt=0)
    message: str | None = None


class NegotiationResponse(BaseModel):
    id: UUID
    match_id: UUID
    proposed_by: UUID
    delivery_fee_cents: int
    message: str | None
    status: NegotiationStatus
    expires_at: datetime
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class NegotiationRespondInput(BaseModel):
    action: str = Field(..., pattern="^(accept|reject|counter)$")
    counter_fee_cents: int | None = Field(None, gt=0)
    message: str | None = None
