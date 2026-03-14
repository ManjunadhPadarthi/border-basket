import math
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from shared.database import get_db
from shared.schemas.common import PaginationParams
from services.user.dependencies import get_current_user
from services.user.models import User

from .schemas import (
    EscrowCreateRequest,
    EscrowRefundRequest,
    EscrowResponse,
    TransactionListResponse,
    TransactionResponse,
)
from . import service

router = APIRouter()


@router.post("/", response_model=EscrowResponse, status_code=201)
async def create_escrow(
    payload: EscrowCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    escrow = await service.create_escrow(
        db=db, payload=payload, requester_trust_tier=current_user.trust_tier
    )
    return escrow


@router.get("/{escrow_id}", response_model=EscrowResponse)
async def get_escrow(
    escrow_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    return await service.get_escrow_by_id(db, escrow_id)


@router.post("/{escrow_id}/release", response_model=EscrowResponse)
async def release_escrow(
    escrow_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.release_escrow(db, escrow_id)


@router.post("/{escrow_id}/refund", response_model=EscrowResponse)
async def refund_escrow(
    escrow_id: UUID,
    payload: EscrowRefundRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.refund_escrow(db, escrow_id, reason=payload.reason)


@router.post("/{escrow_id}/freeze", response_model=EscrowResponse)
async def freeze_escrow(
    escrow_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.freeze_escrow(db, escrow_id)


@router.get("/transaction/{transaction_id}", response_model=EscrowResponse)
async def get_escrow_by_transaction(
    transaction_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    return await service.get_escrow_by_transaction_id(db, transaction_id)


@router.get("/me/transactions", response_model=TransactionListResponse)
async def get_my_transactions(
    page: int = 1,
    size: int = 20,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    pagination = PaginationParams(page=page, size=size)
    items, total = await service.get_user_transactions(
        db, current_user.id, pagination
    )
    return TransactionListResponse(
        items=[TransactionResponse.model_validate(t) for t in items],
        total=total,
        page=pagination.page,
        size=pagination.size,
        pages=math.ceil(total / pagination.size) if total else 0,
    )


@router.post("/webhooks/stripe")
async def stripe_webhook(
    request: Request,
    stripe_signature: str = Header(alias="Stripe-Signature"),
):
    raw_body = await request.body()
    result = await service.handle_stripe_webhook(raw_body, stripe_signature)
    return result
