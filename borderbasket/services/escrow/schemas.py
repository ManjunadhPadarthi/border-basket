from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from shared.schemas.common import PaginatedResponse

from .models import EscrowStatus, TransactionStatus, TransactionType


class EscrowCreateRequest(BaseModel):
    transaction_id: UUID
    requester_id: UUID
    traveler_id: UUID
    item_cost_cents: int = Field(gt=0)
    delivery_fee_cents: int = Field(ge=0)
    currency: str = "usd"


class EscrowResponse(BaseModel):
    id: UUID
    transaction_id: UUID
    requester_id: UUID
    traveler_id: UUID
    item_cost_cents: int
    delivery_fee_cents: int
    platform_fee_cents: int
    total_amount_cents: int
    currency: str
    status: EscrowStatus
    stripe_payment_intent_id: str | None = None
    stripe_transfer_id: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class EscrowReleaseRequest(BaseModel):
    escrow_id: UUID


class EscrowRefundRequest(BaseModel):
    escrow_id: UUID
    reason: str | None = None


class TransactionResponse(BaseModel):
    id: UUID
    escrow_id: UUID
    type: TransactionType
    amount_cents: int
    currency: str
    status: TransactionStatus
    stripe_id: str | None = None
    description: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


TransactionListResponse = PaginatedResponse[TransactionResponse]
