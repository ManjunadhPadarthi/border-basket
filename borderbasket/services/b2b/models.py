import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from shared.models.base import UUID, Base, TimestampMixin


class KYCStatus(str, enum.Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class AccountTier(str, enum.Enum):
    BASIC = "BASIC"
    PREMIUM = "PREMIUM"
    ENTERPRISE = "ENTERPRISE"


class TeamRole(str, enum.Enum):
    OWNER = "OWNER"
    ADMIN = "ADMIN"
    MANAGER = "MANAGER"
    MEMBER = "MEMBER"


class BulkRequestStatus(str, enum.Enum):
    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    PROCESSING = "PROCESSING"
    PARTIAL = "PARTIAL"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class InvoiceStatus(str, enum.Enum):
    DRAFT = "DRAFT"
    SENT = "SENT"
    PAID = "PAID"
    OVERDUE = "OVERDUE"
    CANCELLED = "CANCELLED"


class CorporateAccount(Base, TimestampMixin):
    __tablename__ = "corporate_accounts"

    company_name: Mapped[str] = mapped_column(String(255), nullable=False)
    registration_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    tax_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    industry: Mapped[str | None] = mapped_column(String(100), nullable=True)
    country: Mapped[str] = mapped_column(String(100), nullable=False)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("users.id"), nullable=False, index=True
    )
    kyc_status: Mapped[KYCStatus] = mapped_column(
        Enum(KYCStatus, name="b2b_kyc_status_enum", create_constraint=True),
        nullable=False,
        default=KYCStatus.PENDING,
        server_default=KYCStatus.PENDING.value,
    )
    kyc_documents_keys: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    tier: Mapped[AccountTier] = mapped_column(
        Enum(AccountTier, name="b2b_account_tier_enum", create_constraint=True),
        nullable=False,
        default=AccountTier.BASIC,
        server_default=AccountTier.BASIC.value,
    )
    monthly_volume_limit_cents: Mapped[int] = mapped_column(
        Integer, default=5_000_000, server_default="5000000"
    )
    current_month_volume_cents: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0"
    )


class TeamMember(Base, TimestampMixin):
    __tablename__ = "team_members"

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("corporate_accounts.id"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("users.id"), nullable=False, index=True
    )
    role: Mapped[TeamRole] = mapped_column(
        Enum(TeamRole, name="b2b_team_role_enum", create_constraint=True),
        nullable=False,
        default=TeamRole.MEMBER,
        server_default=TeamRole.MEMBER.value,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    invited_by: Mapped[uuid.UUID | None] = mapped_column(UUID(), nullable=True)
    permissions: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class BulkRequest(Base, TimestampMixin):
    __tablename__ = "bulk_requests"

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("corporate_accounts.id"), nullable=False, index=True
    )
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    total_items: Mapped[int] = mapped_column(Integer, nullable=False)
    items_data: Mapped[list] = mapped_column(JSON, nullable=False)
    status: Mapped[BulkRequestStatus] = mapped_column(
        Enum(BulkRequestStatus, name="b2b_bulk_status_enum", create_constraint=True),
        nullable=False,
        default=BulkRequestStatus.DRAFT,
        server_default=BulkRequestStatus.DRAFT.value,
    )
    volume_discount_pct: Mapped[float] = mapped_column(
        Float, default=0.0, server_default="0.0"
    )


class Invoice(Base, TimestampMixin):
    __tablename__ = "invoices"

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUID(), ForeignKey("corporate_accounts.id"), nullable=False, index=True
    )
    invoice_number: Mapped[str] = mapped_column(
        String(50), unique=True, nullable=False
    )
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    subtotal_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    discount_cents: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    tax_cents: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    total_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[InvoiceStatus] = mapped_column(
        Enum(InvoiceStatus, name="b2b_invoice_status_enum", create_constraint=True),
        nullable=False,
        default=InvoiceStatus.DRAFT,
        server_default=InvoiceStatus.DRAFT.value,
    )
    due_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    paid_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    line_items: Mapped[list] = mapped_column(JSON, nullable=False)
