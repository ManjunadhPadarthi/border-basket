import logging
import math
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.audit import audit, AuditAction
from shared.events.kafka import get_producer
from shared.schemas.events import LoanIssuedEvent, LoanRepaidEvent
from services.escrow.models import EscrowAccount, EscrowStatus
from services.user.models import User

from .models import (
    CreditScore,
    Loan,
    LoanRepayment,
    LoanStatus,
    RepaymentSource,
)
from .schemas import LoanApplyRequest, LoanEligibilityResponse

logger = logging.getLogger(__name__)

MIN_CREDIT_SCORE = 400
MAX_ESCROW_LTV = 0.80
DEFAULT_LOAN_TERM_DAYS = 30


def _compute_score(
    completed_transactions: int,
    trust_score: int,
    disputes_lost: int,
) -> int:
    score = 500
    score += min(completed_transactions * 50, 300)
    score += trust_score * 2
    score -= disputes_lost * 100
    return max(0, min(score, 1000))


def _interest_rate_for_score(score: int) -> int:
    if score >= 800:
        return 300
    if score >= 600:
        return 500
    return 800


async def calculate_credit_score(db: AsyncSession, user_id: UUID) -> CreditScore:
    user_result = await db.execute(select(User).where(User.id == user_id))
    user = user_result.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    completed_q = select(func.count()).select_from(EscrowAccount).where(
        ((EscrowAccount.traveler_id == user_id) | (EscrowAccount.requester_id == user_id)),
        EscrowAccount.status == EscrowStatus.RELEASED,
    )
    completed_transactions = (await db.execute(completed_q)).scalar() or 0

    volume_q = select(func.coalesce(func.sum(EscrowAccount.total_amount_cents), 0)).where(
        ((EscrowAccount.traveler_id == user_id) | (EscrowAccount.requester_id == user_id)),
        EscrowAccount.status == EscrowStatus.RELEASED,
    )
    total_volume_cents = (await db.execute(volume_q)).scalar() or 0

    disputes_lost = 0

    trust_score = user.trust_score

    score = _compute_score(completed_transactions, trust_score, disputes_lost)

    now = datetime.now(timezone.utc)
    result = await db.execute(
        select(CreditScore).where(CreditScore.user_id == user_id)
    )
    credit = result.scalar_one_or_none()

    if credit is None:
        credit = CreditScore(
            user_id=user_id,
            score=score,
            completed_transactions=completed_transactions,
            total_volume_cents=total_volume_cents,
            disputes_lost=disputes_lost,
            trust_score=trust_score,
            last_calculated_at=now,
        )
        db.add(credit)
    else:
        credit.score = score
        credit.completed_transactions = completed_transactions
        credit.total_volume_cents = total_volume_cents
        credit.disputes_lost = disputes_lost
        credit.trust_score = trust_score
        credit.last_calculated_at = now

    await db.flush()
    return credit


async def get_credit_score(db: AsyncSession, user_id: UUID) -> CreditScore:
    result = await db.execute(
        select(CreditScore).where(CreditScore.user_id == user_id)
    )
    credit = result.scalar_one_or_none()
    if credit is None:
        return await calculate_credit_score(db, user_id)
    return credit


async def check_loan_eligibility(
    db: AsyncSession, user_id: UUID, escrow_id: UUID
) -> LoanEligibilityResponse:
    credit = await get_credit_score(db, user_id)

    escrow_result = await db.execute(
        select(EscrowAccount).where(EscrowAccount.id == escrow_id)
    )
    escrow = escrow_result.scalar_one_or_none()
    if escrow is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Escrow account not found"
        )

    if escrow.status != EscrowStatus.LOCKED:
        return LoanEligibilityResponse(
            eligible=False,
            max_amount_cents=0,
            interest_rate_bps=0,
            reason=f"Escrow is not locked (status: {escrow.status.value})",
        )

    if credit.score < MIN_CREDIT_SCORE:
        return LoanEligibilityResponse(
            eligible=False,
            max_amount_cents=0,
            interest_rate_bps=0,
            reason=f"Credit score {credit.score} is below minimum {MIN_CREDIT_SCORE}",
        )

    max_amount = math.floor(escrow.total_amount_cents * MAX_ESCROW_LTV)
    rate = _interest_rate_for_score(credit.score)

    return LoanEligibilityResponse(
        eligible=True,
        max_amount_cents=max_amount,
        interest_rate_bps=rate,
        reason=None,
    )


async def apply_for_loan(
    db: AsyncSession, user_id: UUID, payload: LoanApplyRequest
) -> Loan:
    eligibility = await check_loan_eligibility(db, user_id, payload.escrow_id)

    if not eligibility.eligible:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Not eligible for a loan: {eligibility.reason}",
        )

    if payload.principal_cents > eligibility.max_amount_cents:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Requested amount {payload.principal_cents} exceeds "
                f"maximum {eligibility.max_amount_cents} cents"
            ),
        )

    interest_cents = math.ceil(
        payload.principal_cents * eligibility.interest_rate_bps / 10_000
    )
    total_due = payload.principal_cents + interest_cents

    loan = Loan(
        borrower_id=user_id,
        escrow_id=payload.escrow_id,
        loan_type=payload.loan_type,
        principal_cents=payload.principal_cents,
        interest_rate_bps=eligibility.interest_rate_bps,
        interest_cents=interest_cents,
        total_due_cents=total_due,
        status=LoanStatus.PENDING,
        due_date=datetime.now(timezone.utc) + timedelta(days=DEFAULT_LOAN_TERM_DAYS),
        auto_repay=True,
    )
    db.add(loan)
    await db.flush()

    return loan


async def approve_loan(db: AsyncSession, loan_id: UUID) -> Loan:
    loan = await _get_loan_or_404(db, loan_id)

    if loan.status != LoanStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot approve loan in status {loan.status.value}",
        )

    now = datetime.now(timezone.utc)
    loan.status = LoanStatus.DISBURSED
    loan.disbursed_at = now
    await db.flush()

    try:
        producer = await get_producer()
        await producer.publish(
            "finance.events",
            LoanIssuedEvent(
                timestamp=now,
                loan_id=loan.id,
                user_id=loan.borrower_id,
                amount_cents=loan.principal_cents,
                escrow_id=loan.escrow_id,
            ),
        )
    except Exception:
        logger.exception("Failed to publish LoanIssuedEvent for loan %s", loan_id)

    await audit(db, action=AuditAction.LOAN_ISSUED, user_id=loan.borrower_id, resource_type="loan", resource_id=loan.id, detail=f"amount={loan.principal_cents}c")
    return loan


async def process_repayment(
    db: AsyncSession,
    loan_id: UUID,
    amount_cents: int,
    source: RepaymentSource,
    transaction_reference: str | None = None,
) -> LoanRepayment:
    loan = await _get_loan_or_404(db, loan_id)

    if loan.status not in (LoanStatus.DISBURSED, LoanStatus.APPROVED):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot repay loan in status {loan.status.value}",
        )

    existing_q = select(func.coalesce(func.sum(LoanRepayment.amount_cents), 0)).where(
        LoanRepayment.loan_id == loan_id
    )
    already_paid = (await db.execute(existing_q)).scalar() or 0
    remaining = loan.total_due_cents - already_paid

    if amount_cents > remaining:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Amount {amount_cents} exceeds remaining balance {remaining} cents",
        )

    repayment = LoanRepayment(
        loan_id=loan_id,
        amount_cents=amount_cents,
        source=source,
        transaction_reference=transaction_reference,
    )
    db.add(repayment)

    if already_paid + amount_cents >= loan.total_due_cents:
        loan.status = LoanStatus.REPAID
        loan.repaid_at = datetime.now(timezone.utc)

        try:
            producer = await get_producer()
            await producer.publish(
                "finance.events",
                LoanRepaidEvent(
                    timestamp=datetime.now(timezone.utc),
                    loan_id=loan.id,
                    user_id=loan.borrower_id,
                ),
            )
        except Exception:
            logger.exception("Failed to publish LoanRepaidEvent for loan %s", loan_id)

        await audit(db, action=AuditAction.LOAN_REPAID, user_id=loan.borrower_id, resource_type="loan", resource_id=loan.id)

    await db.flush()
    return repayment


async def auto_repay_from_escrow(db: AsyncSession, escrow_id: UUID) -> list[Loan]:
    loans_q = select(Loan).where(
        Loan.escrow_id == escrow_id,
        Loan.auto_repay.is_(True),
        Loan.status.in_([LoanStatus.DISBURSED, LoanStatus.APPROVED]),
    )
    loans = (await db.execute(loans_q)).scalars().all()

    repaid_loans: list[Loan] = []
    for loan in loans:
        existing_q = select(
            func.coalesce(func.sum(LoanRepayment.amount_cents), 0)
        ).where(LoanRepayment.loan_id == loan.id)
        already_paid = (await db.execute(existing_q)).scalar() or 0
        remaining = loan.total_due_cents - already_paid

        if remaining <= 0:
            continue

        await process_repayment(
            db,
            loan.id,
            remaining,
            RepaymentSource.ESCROW_RELEASE,
            transaction_reference=f"auto-repay-escrow-{escrow_id}",
        )
        repaid_loans.append(loan)

    return repaid_loans


async def list_user_loans(
    db: AsyncSession, user_id: UUID, page: int = 1, size: int = 20
) -> tuple[list[Loan], int]:
    offset = (page - 1) * size

    count_q = select(func.count()).select_from(Loan).where(
        Loan.borrower_id == user_id
    )
    total = (await db.execute(count_q)).scalar() or 0

    rows_q = (
        select(Loan)
        .where(Loan.borrower_id == user_id)
        .order_by(Loan.created_at.desc())
        .offset(offset)
        .limit(size)
    )
    rows = (await db.execute(rows_q)).scalars().all()

    return list(rows), total


async def get_loan(db: AsyncSession, loan_id: UUID) -> Loan:
    return await _get_loan_or_404(db, loan_id)


async def _get_loan_or_404(db: AsyncSession, loan_id: UUID) -> Loan:
    result = await db.execute(select(Loan).where(Loan.id == loan_id))
    loan = result.scalar_one_or_none()
    if loan is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Loan not found"
        )
    return loan
