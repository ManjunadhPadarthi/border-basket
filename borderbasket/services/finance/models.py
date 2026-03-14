import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from shared.models.base import UUID, Base, TimestampMixin


class LoanType(str, enum.Enum):
    ESCROW_ADVANCE = "ESCROW_ADVANCE"
    PRE_TRIP_ADVANCE = "PRE_TRIP_ADVANCE"


class LoanStatus(str, enum.Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    DISBURSED = "DISBURSED"
    REPAID = "REPAID"
    DEFAULTED = "DEFAULTED"
    CANCELLED = "CANCELLED"


class RepaymentSource(str, enum.Enum):
    ESCROW_RELEASE = "ESCROW_RELEASE"
    MANUAL = "MANUAL"
    PLATFORM_DEDUCTION = "PLATFORM_DEDUCTION"


class CreditScore(Base, TimestampMixin):
    __tablename__ = "credit_scores"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), unique=True, nullable=False, index=True
    )
    score: Mapped[int] = mapped_column(Integer, default=500, server_default="500")
    completed_transactions: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0"
    )
    total_volume_cents: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0"
    )
    disputes_lost: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    trust_score: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_calculated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class Loan(Base, TimestampMixin):
    __tablename__ = "loans"

    borrower_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), nullable=False, index=True
    )
    escrow_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), nullable=False, index=True
    )
    loan_type: Mapped[LoanType] = mapped_column(
        Enum(LoanType, name="loan_type_enum", create_constraint=True),
        nullable=False,
    )
    principal_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    interest_rate_bps: Mapped[int] = mapped_column(Integer, nullable=False)
    interest_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    total_due_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[LoanStatus] = mapped_column(
        Enum(LoanStatus, name="loan_status_enum", create_constraint=True),
        nullable=False,
        default=LoanStatus.PENDING,
        server_default=LoanStatus.PENDING.value,
        index=True,
    )
    disbursed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    due_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    repaid_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    auto_repay: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true"
    )


class LoanRepayment(Base, TimestampMixin):
    __tablename__ = "loan_repayments"

    loan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(),
        ForeignKey("loans.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[RepaymentSource] = mapped_column(
        Enum(RepaymentSource, name="repayment_source_enum", create_constraint=True),
        nullable=False,
    )
    transaction_reference: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )
