import enum
import uuid

from sqlalchemy import Enum, ForeignKey, Integer, String, Text
from shared.models.base import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from shared.models.base import Base, TimestampMixin


class EscrowStatus(str, enum.Enum):
    PENDING = "PENDING"
    LOCKED = "LOCKED"
    RELEASED = "RELEASED"
    REFUNDED = "REFUNDED"
    FROZEN = "FROZEN"
    PARTIALLY_RELEASED = "PARTIALLY_RELEASED"


class TransactionType(str, enum.Enum):
    CHARGE = "CHARGE"
    RELEASE = "RELEASE"
    REFUND = "REFUND"
    FREEZE = "FREEZE"
    COMMISSION = "COMMISSION"


class TransactionStatus(str, enum.Enum):
    PENDING = "PENDING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class EscrowAccount(Base, TimestampMixin):
    __tablename__ = "escrow_accounts"

    transaction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), unique=True, nullable=False, index=True
    )
    requester_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("users.id"), nullable=False, index=True
    )
    traveler_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("users.id"), nullable=False, index=True
    )
    item_cost_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    delivery_fee_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    platform_fee_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    total_amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="usd")
    status: Mapped[EscrowStatus] = mapped_column(
        Enum(EscrowStatus, name="escrow_status_enum", create_constraint=True),
        nullable=False,
        default=EscrowStatus.PENDING,
        server_default=EscrowStatus.PENDING.value,
        index=True,
    )
    stripe_payment_intent_id: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )
    stripe_transfer_id: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )

    transactions: Mapped[list["Transaction"]] = relationship(
        back_populates="escrow", cascade="all, delete-orphan", lazy="selectin"
    )


class Transaction(Base, TimestampMixin):
    __tablename__ = "transactions"

    escrow_id: Mapped[uuid.UUID] = mapped_column(
        UUID(),
        ForeignKey("escrow_accounts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    type: Mapped[TransactionType] = mapped_column(
        Enum(TransactionType, name="transaction_type_enum", create_constraint=True),
        nullable=False,
    )
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[TransactionStatus] = mapped_column(
        Enum(TransactionStatus, name="transaction_status_enum", create_constraint=True),
        nullable=False,
        default=TransactionStatus.PENDING,
        server_default=TransactionStatus.PENDING.value,
    )
    stripe_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    escrow: Mapped["EscrowAccount"] = relationship(back_populates="transactions")
