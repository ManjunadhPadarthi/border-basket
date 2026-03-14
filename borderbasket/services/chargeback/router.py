import math
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from services.user.dependencies import get_current_user
from services.user.models import User
from shared.database import get_db

from . import service
from .models import ChargebackStatus, FraudFlag
from .schemas import (
    ChargebackCreateRequest,
    ChargebackListResponse,
    ChargebackResponse,
    DashboardStats,
    EvidenceBundleResponse,
    FraudFlagListResponse,
    FraudFlagResponse,
    PayoutHoldCreateRequest,
    PayoutHoldListResponse,
    PayoutHoldResponse,
    PrePaymentCheckRequest,
    PrePaymentCheckResponse,
)

router = APIRouter()


# ---------------------------------------------------------------------------
# Pre-payment check (Layer 1)
# ---------------------------------------------------------------------------

@router.post("/pre-check", response_model=PrePaymentCheckResponse)
async def pre_payment_check(
    payload: PrePaymentCheckRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.run_pre_payment_check(db, payload)


# ---------------------------------------------------------------------------
# Chargebacks (Layer 2)
# ---------------------------------------------------------------------------

@router.post("/chargebacks", response_model=ChargebackResponse, status_code=201)
async def create_chargeback(
    payload: ChargebackCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.record_chargeback(db, payload, user_id=current_user.id)


@router.get("/chargebacks", response_model=ChargebackListResponse)
async def list_chargebacks(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    status: ChargebackStatus | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = await service.list_chargebacks(db, page, size, status)
    return ChargebackListResponse(
        items=[ChargebackResponse.model_validate(i) for i in items],
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


@router.get("/chargebacks/{chargeback_id}", response_model=ChargebackResponse)
async def get_chargeback(
    chargeback_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service._get_chargeback_or_404(db, chargeback_id)


@router.post(
    "/chargebacks/{chargeback_id}/collect-evidence",
    response_model=EvidenceBundleResponse,
)
async def collect_evidence(
    chargeback_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.auto_collect_evidence(db, chargeback_id)


@router.post(
    "/chargebacks/{chargeback_id}/submit",
    response_model=ChargebackResponse,
)
async def submit_evidence(
    chargeback_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.auto_submit_evidence(db, chargeback_id)


# ---------------------------------------------------------------------------
# Payout holds (Layer 3)
# ---------------------------------------------------------------------------

@router.post("/payout-holds", response_model=PayoutHoldResponse, status_code=201)
async def create_payout_hold(
    payload: PayoutHoldCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.create_payout_hold(
        db,
        transaction_id=payload.transaction_id,
        user_id=payload.user_id,
        amount_cents=payload.amount_cents,
        trust_tier=payload.trust_tier,
    )


@router.get("/payout-holds", response_model=PayoutHoldListResponse)
async def list_payout_holds(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    released: bool | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = await service.list_payout_holds(db, page, size, released)
    return PayoutHoldListResponse(
        items=[PayoutHoldResponse.model_validate(i) for i in items],
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


@router.post(
    "/payout-holds/{hold_id}/release",
    response_model=PayoutHoldResponse,
)
async def release_payout_hold(
    hold_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.release_payout(db, hold_id)


# ---------------------------------------------------------------------------
# Fraud flags (Layer 4)
# ---------------------------------------------------------------------------

@router.get("/fraud-flags", response_model=FraudFlagListResponse)
async def list_fraud_flags(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    resolved: bool | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = await service.list_fraud_flags(db, page, size, resolved)
    return FraudFlagListResponse(
        items=[FraudFlagResponse.model_validate(i) for i in items],
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


@router.post(
    "/fraud-flags/{flag_id}/resolve",
    response_model=FraudFlagResponse,
)
async def resolve_fraud_flag(
    flag_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = await db.execute(
        select(FraudFlag).where(FraudFlag.id == flag_id)
    )
    flag = result.scalar_one_or_none()
    if flag is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Fraud flag not found.",
        )
    flag.resolved = True
    await db.flush()
    return flag


# ---------------------------------------------------------------------------
# Dashboard (Layer 5/6)
# ---------------------------------------------------------------------------

@router.get("/dashboard", response_model=DashboardStats)
async def get_dashboard(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.get_dashboard_stats(db)
