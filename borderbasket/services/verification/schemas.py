from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field


class OCRResult(BaseModel):
    passenger_name: str | None = None
    flight_number: str | None = None
    departure_city: str | None = None
    arrival_city: str | None = None
    departure_datetime: datetime | None = None
    pnr: str | None = None


class ReceiptOCRResult(BaseModel):
    store_name: str | None = None
    item_name: str | None = None
    price_cents: int | None = None
    purchase_date: date | None = None


class FlightAPIResult(BaseModel):
    flight_exists: bool = False
    route_matches: bool = False
    date_matches: bool = False
    status: str = "unknown"


class FlightVerificationResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    trip_id: UUID
    traveler_id: UUID
    passenger_name_extracted: str | None = None
    flight_number: str | None = None
    departure_city: str | None = None
    arrival_city: str | None = None
    departure_datetime: datetime | None = None
    booking_reference_pnr: str | None = None
    name_match_score: float | None = None
    status: str
    rejection_reason: str | None = None
    s3_key: str
    raw_ocr_text: str | None = None
    created_at: datetime
    updated_at: datetime


class ReceiptVerificationResponse(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    request_id: UUID
    traveler_id: UUID
    store_name: str | None = None
    item_name_extracted: str | None = None
    price_extracted_cents: int | None = None
    purchase_date: date | None = None
    status: str
    rejection_reason: str | None = None
    s3_key: str
    raw_ocr_text: str | None = None
    created_at: datetime
    updated_at: datetime
