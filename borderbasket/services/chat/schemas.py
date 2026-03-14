from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from shared.schemas.common import PaginatedResponse


class ChatRoomCreate(BaseModel):
    transaction_id: UUID
    participant_2_id: UUID


class ChatRoomResponse(BaseModel):
    room_id: UUID
    transaction_id: UUID
    participant_ids: list[UUID]
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class MessageCreateRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=5000)
    message_type: str = "TEXT"


class MessageResponse(BaseModel):
    id: UUID
    room_id: UUID
    sender_id: UUID
    content: str
    is_filtered: bool
    message_type: str
    image_s3_key: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    is_read: bool
    created_at: datetime

    model_config = {"from_attributes": True}


MessageListResponse = PaginatedResponse[MessageResponse]


class LocationRequest(BaseModel):
    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)


class ViolationResponse(BaseModel):
    violation_count: int
    action_taken: str
    reason: str

    model_config = {"from_attributes": True}


class WebSocketMessage(BaseModel):
    type: str
    data: dict[str, Any]
