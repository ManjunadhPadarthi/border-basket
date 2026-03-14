import math
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from shared.database import get_db
from services.user.dependencies import get_current_user
from services.user.models import User

from . import service
from .schemas import (
    CreditScoreResponse,
    LoanApplyRequest,
    LoanEligibilityResponse,
    LoanListResponse,
    LoanResponse,
    RepaymentRequest,
    RepaymentResponse,
)

router = APIRouter()


@router.get("/credit-score/me", response_model=CreditScoreResponse)
async def get_my_credit_score(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    credit = await service.get_credit_score(db, current_user.id)
    return credit


@router.post("/credit-score/calculate", response_model=CreditScoreResponse)
async def recalculate_credit_score(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    credit = await service.calculate_credit_score(db, current_user.id)
    return credit


@router.get("/eligibility/{escrow_id}", response_model=LoanEligibilityResponse)
async def check_eligibility(
    escrow_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.check_loan_eligibility(db, current_user.id, escrow_id)


@router.post("/loans", response_model=LoanResponse, status_code=201)
async def apply_for_loan(
    payload: LoanApplyRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    loan = await service.apply_for_loan(db, current_user.id, payload)
    return loan


@router.get("/loans/me", response_model=LoanListResponse)
async def list_my_loans(
    page: int = 1,
    size: int = 20,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = await service.list_user_loans(
        db, current_user.id, page=page, size=size
    )
    return LoanListResponse(
        items=[LoanResponse.model_validate(i) for i in items],
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


@router.get("/loans/{loan_id}", response_model=LoanResponse)
async def get_loan(
    loan_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.get_loan(db, loan_id)


@router.post("/loans/{loan_id}/approve", response_model=LoanResponse)
async def approve_loan(
    loan_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.approve_loan(db, loan_id)


@router.post("/loans/{loan_id}/repay", response_model=RepaymentResponse)
async def repay_loan(
    loan_id: UUID,
    payload: RepaymentRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    repayment = await service.process_repayment(
        db,
        loan_id,
        amount_cents=payload.amount_cents,
        source=payload.source,
        transaction_reference=payload.transaction_reference,
    )
    return repayment


@router.post("/auto-repay/{escrow_id}", response_model=list[LoanResponse])
async def trigger_auto_repay(
    escrow_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    loans = await service.auto_repay_from_escrow(db, escrow_id)
    return loans
