import math
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from shared.database import get_db
from services.user.dependencies import get_current_user
from services.user.models import User

from . import service
from .schemas import (
    ClaimCreateRequest,
    ClaimListResponse,
    ClaimResponse,
    PolicyCreateRequest,
    PolicyListResponse,
    PolicyResponse,
    PremiumEstimateRequest,
    PremiumEstimateResponse,
)

router = APIRouter()


@router.post("/estimate", response_model=PremiumEstimateResponse)
async def estimate_premium(
    payload: PremiumEstimateRequest,
    _current_user: User = Depends(get_current_user),
):
    result = service.calculate_premium(
        payload.item_value_cents,
        payload.route_origin,
        payload.route_destination,
        payload.trust_tier,
    )
    return PremiumEstimateResponse(**result)


@router.post("/policies", response_model=PolicyResponse, status_code=201)
async def create_policy(
    payload: PolicyCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    policy = await service.create_policy(db, current_user.id, payload)
    return policy


@router.get("/policies/me", response_model=PolicyListResponse)
async def list_my_policies(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = await service.list_user_policies(
        db, current_user.id, page, size
    )
    return PolicyListResponse(
        items=[PolicyResponse.model_validate(p) for p in items],
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


@router.get("/policies/{policy_id}", response_model=PolicyResponse)
async def get_policy(
    policy_id: UUID,
    db: AsyncSession = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    return await service.get_policy(db, policy_id)


@router.post("/claims", response_model=ClaimResponse, status_code=201)
async def file_claim(
    payload: ClaimCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    claim = await service.file_claim(db, current_user.id, payload)
    return claim


@router.get("/claims", response_model=ClaimListResponse)
async def list_claims(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    status_filter: str | None = Query(None, alias="status"),
    db: AsyncSession = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    items, total = await service.list_claims(db, page, size, status_filter)
    return ClaimListResponse(
        items=[ClaimResponse.model_validate(c) for c in items],
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


@router.get("/claims/{claim_id}", response_model=ClaimResponse)
async def get_claim(
    claim_id: UUID,
    db: AsyncSession = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    return await service.get_claim(db, claim_id)


@router.put("/claims/{claim_id}/review", response_model=ClaimResponse)
async def review_claim(
    claim_id: UUID,
    approved: bool = Query(...),
    amount_approved_cents: int | None = Query(None),
    reviewer_notes: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    claim = await service.review_claim(
        db, claim_id, approved, amount_approved_cents, reviewer_notes
    )
    return claim
