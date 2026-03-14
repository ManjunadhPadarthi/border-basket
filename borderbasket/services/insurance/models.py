import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from shared.models.base import UUID, Base, TimestampMixin


class PolicyType(str, enum.Enum):
    BASIC = "BASIC"
    SUPPLEMENTAL = "SUPPLEMENTAL"


class PolicyStatus(str, enum.Enum):
    ACTIVE = "ACTIVE"
    EXPIRED = "EXPIRED"
    CLAIMED = "CLAIMED"
    VOIDED = "VOIDED"


class ClaimStatus(str, enum.Enum):
    FILED = "FILED"
    UNDER_REVIEW = "UNDER_REVIEW"
    APPROVED = "APPROVED"
    DENIED = "DENIED"
    PAID = "PAID"


class InsurancePolicy(Base, TimestampMixin):
    __tablename__ = "insurance_policies"

    transaction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), nullable=False, index=True
    )
    policy_type: Mapped[PolicyType] = mapped_column(
        Enum(PolicyType, name="policy_type_enum", create_constraint=True),
        nullable=False,
        default=PolicyType.BASIC,
        server_default=PolicyType.BASIC.value,
    )
    item_value_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    premium_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    coverage_amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    route_risk_factor: Mapped[float] = mapped_column(
        Float, nullable=False, default=1.0
    )
    trust_tier_discount: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0
    )
    status: Mapped[PolicyStatus] = mapped_column(
        Enum(PolicyStatus, name="policy_status_enum", create_constraint=True),
        nullable=False,
        default=PolicyStatus.ACTIVE,
        server_default=PolicyStatus.ACTIVE.value,
        index=True,
    )
    provider: Mapped[str] = mapped_column(
        String(100), nullable=False, default="borderbasket_internal"
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    claims: Mapped[list["InsuranceClaim"]] = relationship(
        back_populates="policy", cascade="all, delete-orphan", lazy="selectin"
    )


class InsuranceClaim(Base, TimestampMixin):
    __tablename__ = "insurance_claims"

    policy_id: Mapped[uuid.UUID] = mapped_column(
        UUID(),
        ForeignKey("insurance_policies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    dispute_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(), nullable=True, index=True
    )
    claimant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), nullable=False, index=True
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    amount_requested_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    amount_approved_cents: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    status: Mapped[ClaimStatus] = mapped_column(
        Enum(ClaimStatus, name="claim_status_enum", create_constraint=True),
        nullable=False,
        default=ClaimStatus.FILED,
        server_default=ClaimStatus.FILED.value,
        index=True,
    )
    evidence_keys: Mapped[list | None] = mapped_column(JSON, nullable=True)
    reviewer_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    policy: Mapped["InsurancePolicy"] = relationship(back_populates="claims")


class PremiumCalculation(Base, TimestampMixin):
    __tablename__ = "premium_calculations"

    item_value_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    route_origin: Mapped[str] = mapped_column(String(255), nullable=False)
    route_destination: Mapped[str] = mapped_column(String(255), nullable=False)
    trust_tier: Mapped[str] = mapped_column(String(50), nullable=False)
    base_rate: Mapped[float] = mapped_column(Float, nullable=False)
    route_multiplier: Mapped[float] = mapped_column(Float, nullable=False)
    trust_discount: Mapped[float] = mapped_column(Float, nullable=False)
    final_premium_cents: Mapped[int] = mapped_column(Integer, nullable=False)
