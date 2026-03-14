from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from shared.schemas.common import PaginatedResponse

from .models import ProhibitedSeverity


# ── Country Config ──────────────────────────────────────────────────────

class CountryConfigResponse(BaseModel):
    id: UUID
    country_code: str
    country_name: str | None = None
    currency_code: str
    is_active: bool
    compliance_rules: dict | None = None
    tax_rate_bps: int
    local_payment_methods: list | None = None
    max_transaction_cents: int
    requires_customs_declaration: bool
    customs_guidance: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


CountryListResponse = PaginatedResponse[CountryConfigResponse]


class CountryConfigUpdateRequest(BaseModel):
    compliance_rules: dict | None = None
    tax_rate_bps: int | None = None
    local_payment_methods: list | None = None
    max_transaction_cents: int | None = None
    customs_guidance: str | None = None


# ── Prohibited Items ────────────────────────────────────────────────────

class ProhibitedItemResponse(BaseModel):
    id: UUID
    origin_country: str
    destination_country: str
    item_category: str
    item_description: str
    severity: ProhibitedSeverity
    regulation_reference: str | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


ProhibitedItemListResponse = PaginatedResponse[ProhibitedItemResponse]


class ProhibitedItemCreateRequest(BaseModel):
    origin_country: str = Field(..., max_length=3)
    destination_country: str = Field(..., max_length=3)
    item_category: str = Field(..., max_length=100)
    item_description: str
    severity: ProhibitedSeverity = ProhibitedSeverity.BANNED
    regulation_reference: str | None = None


# ── Route Compliance ────────────────────────────────────────────────────

class RouteComplianceCheck(BaseModel):
    origin: str
    destination: str
    is_allowed: bool
    prohibited_items: list[ProhibitedItemResponse]
    customs_required: bool
    customs_guidance: str | None = None
    tax_rate_origin_bps: int
    tax_rate_destination_bps: int


# ── Wallets ─────────────────────────────────────────────────────────────

class WalletResponse(BaseModel):
    id: UUID
    user_id: UUID
    currency_code: str
    balance_cents: int
    is_primary: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class WalletListResponse(BaseModel):
    items: list[WalletResponse]


class WalletTopUpRequest(BaseModel):
    amount_cents: int = Field(..., gt=0)


# ── Currency Conversion ────────────────────────────────────────────────

class CurrencyConvertRequest(BaseModel):
    from_currency: str = Field(..., max_length=3)
    to_currency: str = Field(..., max_length=3)
    amount_cents: int = Field(..., gt=0)


class CurrencyConvertResponse(BaseModel):
    from_currency: str
    to_currency: str
    from_amount_cents: int
    to_amount_cents: int
    rate: float
    rate_valid_until: datetime | None = None


# ── Exchange Rates ──────────────────────────────────────────────────────

class ExchangeRateResponse(BaseModel):
    id: UUID
    from_currency: str
    to_currency: str
    rate: float
    source: str
    valid_from: datetime
    valid_to: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
