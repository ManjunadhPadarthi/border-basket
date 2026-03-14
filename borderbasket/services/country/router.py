import math
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from services.user.dependencies import get_current_user
from services.user.models import User
from shared.database import get_db

from . import service
from .schemas import (
    CountryConfigResponse,
    CountryConfigUpdateRequest,
    CountryListResponse,
    CurrencyConvertRequest,
    CurrencyConvertResponse,
    ExchangeRateResponse,
    ProhibitedItemCreateRequest,
    ProhibitedItemListResponse,
    ProhibitedItemResponse,
    RouteComplianceCheck,
    WalletListResponse,
    WalletResponse,
    WalletTopUpRequest,
)

router = APIRouter()


# ── Country Config ──────────────────────────────────────────────────────


class _CountryCreateBody(BaseModel):
    country_code: str = Field(..., max_length=3)
    country_name: str | None = None
    currency_code: str = Field("USD", max_length=3)


class _ExchangeRateBody(BaseModel):
    from_currency: str = Field(..., max_length=3)
    to_currency: str = Field(..., max_length=3)
    rate: float = Field(..., gt=0)


class _WalletCreateBody(BaseModel):
    currency_code: str = Field(..., max_length=3)


@router.get("/countries", response_model=CountryListResponse)
async def list_countries(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    active_only: bool = Query(True),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = await service.list_countries(db, page, size, active_only)
    return CountryListResponse(
        items=[CountryConfigResponse.model_validate(c) for c in items],
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


@router.get("/countries/{code}", response_model=CountryConfigResponse)
async def get_country_config(
    code: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.get_country_config(db, code)


@router.put("/countries/{code}", response_model=CountryConfigResponse)
async def update_country_config(
    code: str,
    payload: CountryConfigUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.update_country_config(db, code, payload)


@router.post("/countries", response_model=CountryConfigResponse, status_code=201)
async def create_country_config(
    payload: _CountryCreateBody,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.create_country_config(
        db,
        country_code=payload.country_code,
        country_name=payload.country_name,
        currency_code=payload.currency_code,
    )


# ── Prohibited Items ────────────────────────────────────────────────────


@router.post(
    "/prohibited-items",
    response_model=ProhibitedItemResponse,
    status_code=201,
)
async def add_prohibited_item(
    payload: ProhibitedItemCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.add_prohibited_item(db, payload)


@router.get("/prohibited-items", response_model=ProhibitedItemListResponse)
async def list_prohibited_items(
    origin: str | None = Query(None),
    destination: str | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items, total = await service.list_prohibited_items(
        db, origin=origin, destination=destination, page=page, size=size
    )
    return ProhibitedItemListResponse(
        items=[ProhibitedItemResponse.model_validate(i) for i in items],
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


# ── Route Compliance ────────────────────────────────────────────────────


@router.get(
    "/compliance/{origin}/{destination}",
    response_model=RouteComplianceCheck,
)
async def check_route_compliance(
    origin: str,
    destination: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.check_route_compliance(db, origin, destination)


# ── Wallets ─────────────────────────────────────────────────────────────


@router.get("/wallets/me", response_model=WalletListResponse)
async def get_my_wallets(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    wallets = await service.get_user_wallets(db, current_user.id)
    return WalletListResponse(
        items=[WalletResponse.model_validate(w) for w in wallets]
    )


@router.post("/wallets", response_model=WalletResponse, status_code=201)
async def create_wallet(
    payload: _WalletCreateBody,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.create_wallet(
        db, user_id=current_user.id, currency_code=payload.currency_code
    )


@router.post("/wallets/{wallet_id}/topup", response_model=WalletResponse)
async def topup_wallet(
    wallet_id: UUID,
    payload: WalletTopUpRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.topup_wallet(
        db,
        wallet_id=wallet_id,
        user_id=current_user.id,
        amount_cents=payload.amount_cents,
    )


# ── Currency Conversion ────────────────────────────────────────────────


@router.post("/currency/convert", response_model=CurrencyConvertResponse)
async def convert_currency(
    payload: CurrencyConvertRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.convert_currency(
        db,
        from_currency=payload.from_currency,
        to_currency=payload.to_currency,
        amount_cents=payload.amount_cents,
    )


# ── Exchange Rates ──────────────────────────────────────────────────────


@router.post(
    "/exchange-rates",
    response_model=ExchangeRateResponse,
    status_code=201,
)
async def set_exchange_rate(
    payload: _ExchangeRateBody,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await service.set_exchange_rate(
        db,
        from_currency=payload.from_currency,
        to_currency=payload.to_currency,
        rate=payload.rate,
    )


@router.get("/exchange-rates", response_model=list[ExchangeRateResponse])
async def list_exchange_rates(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rates = await service.list_exchange_rates(db)
    return [ExchangeRateResponse.model_validate(r) for r in rates]
