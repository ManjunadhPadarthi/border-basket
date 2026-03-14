from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from .models import EvidenceType, HandoffStatus


class HandoffInitiateRequest(BaseModel):
    transaction_id: UUID
    requester_id: UUID
    traveler_id: UUID
    meeting_location: str | None = None


class HandoffResponse(BaseModel):
    id: UUID
    transaction_id: UUID
    requester_id: UUID
    traveler_id: UUID
    qr_code_data: str
    qr_code_s3_key: str | None = None
    pin_code: str
    status: HandoffStatus
    meeting_location: str | None = None
    qr_expires_at: datetime
    confirmed_at: datetime | None = None
    auto_confirm_at: datetime
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class VerifyQRRequest(BaseModel):
    qr_code_data: str


class VerifyPINRequest(BaseModel):
    pin_code: str = Field(min_length=6, max_length=6)


class GPSSubmitRequest(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy_meters: float | None = Field(default=None, ge=0)


class GPSProximityResponse(BaseModel):
    logged: bool = True
    both_parties_present: bool
    distance_meters: float | None = None
    within_range: bool


class EvidenceUploadResponse(BaseModel):
    evidence_id: UUID
    evidence_type: EvidenceType
    s3_key: str | None = None

    model_config = {"from_attributes": True}


class DeviceFingerprintRequest(BaseModel):
    device_info: dict[str, Any]
    gps_latitude: float | None = Field(default=None, ge=-90, le=90)
    gps_longitude: float | None = Field(default=None, ge=-180, le=180)


class ConfirmHandoffRequest(BaseModel):
    pass


class DisputeRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=2000)
