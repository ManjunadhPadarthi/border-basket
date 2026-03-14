from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from shared.schemas.common import PaginatedResponse
from services.trip.models import TripStatus


class TripCreateRequest(BaseModel):
    origin_city: str = Field(..., min_length=1, max_length=255)
    destination_city: str = Field(..., min_length=1, max_length=255)
    travel_date: datetime
    available_capacity_kg: float = Field(..., gt=0)
    item_size_limit: str | None = Field(None, max_length=100)
    notes: str | None = None


class TripDocumentResponse(BaseModel):
    id: UUID
    trip_id: UUID
    s3_key: str
    filename: str
    content_type: str
    created_at: datetime

    model_config = {"from_attributes": True}


class TripResponse(BaseModel):
    id: UUID
    traveler_id: UUID
    origin_city: str
    destination_city: str
    travel_date: datetime
    available_capacity_kg: float
    item_size_limit: str | None
    status: TripStatus
    notes: str | None
    is_locked: bool
    created_at: datetime
    updated_at: datetime
    traveler_name: str
    traveler_photo: str | None
    traveler_trust_score: int
    document_count: int

    model_config = {"from_attributes": True}


TripListResponse = PaginatedResponse[TripResponse]


class TripSearchParams(BaseModel):
    origin_city: str | None = None
    destination_city: str | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None
    min_capacity: float | None = Field(None, gt=0)
    page: int = Field(1, ge=1)
    size: int = Field(20, ge=1, le=100)


class TripStatusUpdate(BaseModel):
    status: TripStatus
