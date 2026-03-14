from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, computed_field

from shared.schemas.common import PaginatedResponse

from .models import LoanStatus, LoanType, RepaymentSource


class CreditScoreResponse(BaseModel):
    id: UUID
    user_id: UUID
    score: int
    completed_transactions: int
    total_volume_cents: int
    disputes_lost: int
    trust_score: int
    last_calculated_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def tier(self) -> str:
        if self.score >= 800:
            return "EXCELLENT"
        if self.score >= 600:
            return "GOOD"
        if self.score >= 400:
            return "FAIR"
        return "POOR"

    model_config = {"from_attributes": True}


class LoanApplyRequest(BaseModel):
    escrow_id: UUID
    loan_type: LoanType
    principal_cents: int = Field(gt=0)


class LoanResponse(BaseModel):
    id: UUID
    borrower_id: UUID
    escrow_id: UUID
    loan_type: LoanType
    principal_cents: int
    interest_rate_bps: int
    interest_cents: int
    total_due_cents: int
    status: LoanStatus
    disbursed_at: datetime | None = None
    due_date: datetime
    repaid_at: datetime | None = None
    auto_repay: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


LoanListResponse = PaginatedResponse[LoanResponse]


class RepaymentRequest(BaseModel):
    amount_cents: int = Field(gt=0)
    source: RepaymentSource = RepaymentSource.MANUAL
    transaction_reference: str | None = None


class RepaymentResponse(BaseModel):
    id: UUID
    loan_id: UUID
    amount_cents: int
    source: RepaymentSource
    transaction_reference: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class LoanEligibilityResponse(BaseModel):
    eligible: bool
    max_amount_cents: int
    interest_rate_bps: int
    reason: str | None = None
