from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from shared.schemas.common import PaginatedResponse

from .models import (
    AccountTier,
    BulkRequestStatus,
    InvoiceStatus,
    KYCStatus,
    TeamRole,
)


# ── Corporate Account ──


class CompanyCreateRequest(BaseModel):
    company_name: str = Field(..., max_length=255)
    registration_number: str | None = None
    tax_id: str | None = None
    industry: str | None = None
    country: str = Field(..., max_length=100)
    address: str | None = None


class CompanyResponse(BaseModel):
    id: UUID
    company_name: str
    registration_number: str | None = None
    tax_id: str | None = None
    industry: str | None = None
    country: str
    address: str | None = None
    owner_user_id: UUID
    kyc_status: KYCStatus
    kyc_documents_keys: dict | None = None
    is_active: bool
    tier: AccountTier
    monthly_volume_limit_cents: int
    current_month_volume_cents: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


CompanyListResponse = PaginatedResponse[CompanyResponse]


# ── Team Member ──


class TeamMemberAddRequest(BaseModel):
    user_id: UUID
    role: TeamRole = TeamRole.MEMBER


class TeamMemberResponse(BaseModel):
    id: UUID
    company_id: UUID
    user_id: UUID
    role: TeamRole
    is_active: bool
    invited_by: UUID | None = None
    permissions: dict | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


TeamMemberListResponse = PaginatedResponse[TeamMemberResponse]


# ── Bulk Request ──


class BulkRequestCreateRequest(BaseModel):
    name: str = Field(..., max_length=255)
    description: str | None = None
    items_data: list[dict]


class BulkRequestResponse(BaseModel):
    id: UUID
    company_id: UUID
    created_by: UUID
    name: str
    description: str | None = None
    total_items: int
    items_data: list[dict]
    status: BulkRequestStatus
    volume_discount_pct: float
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


BulkRequestListResponse = PaginatedResponse[BulkRequestResponse]


# ── Invoice ──


class InvoiceResponse(BaseModel):
    id: UUID
    company_id: UUID
    invoice_number: str
    period_start: datetime
    period_end: datetime
    subtotal_cents: int
    discount_cents: int
    tax_cents: int
    total_cents: int
    status: InvoiceStatus
    due_date: datetime
    paid_at: datetime | None = None
    line_items: list[dict]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


InvoiceListResponse = PaginatedResponse[InvoiceResponse]


# ── Analytics ──


class SpendAnalytics(BaseModel):
    total_spent_cents: int
    transaction_count: int
    avg_delivery_days: float
    top_routes: list
