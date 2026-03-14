from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from shared.schemas.common import PaginatedResponse


class NotificationResponse(BaseModel):
    id: UUID
    user_id: UUID
    title: str
    body: str
    channel: str
    status: str
    event_type: str
    reference_id: UUID | None = None
    metadata_: dict | None = Field(None, alias="metadata_")
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


NotificationListResponse = PaginatedResponse[NotificationResponse]


class PreferenceResponse(BaseModel):
    id: UUID
    user_id: UUID
    event_type: str
    push_enabled: bool
    sms_enabled: bool
    email_enabled: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class PreferenceUpdateRequest(BaseModel):
    push_enabled: bool | None = None
    sms_enabled: bool | None = None
    email_enabled: bool | None = None


class MarkReadRequest(BaseModel):
    notification_ids: list[UUID]
