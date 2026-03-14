import math
from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import (
    CountryConfig,
    CurrencyExchangeRate,
    CurrencyWallet,
    ProhibitedItem,
)
from .schemas import (
    CountryConfigUpdateRequest,
    CurrencyConvertResponse,
    ProhibitedItemCreateRequest,
    RouteComplianceCheck,
)


# ── Country Config ──────────────────────────────────────────────────────


async def get_country_config(db: AsyncSession, country_code: str) -> CountryConfig:
    result = await db.execute(
        select(CountryConfig).where(CountryConfig.country_code == country_code.upper())
    )
    config = result.scalar_one_or_none()
    if config is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Country config not found for '{country_code}'.",
        )
    return config


async def list_countries(
    db: AsyncSession, page: int = 1, size: int = 20, active_only: bool = True
) -> tuple[list[CountryConfig], int]:
    base = select(CountryConfig)
    if active_only:
        base = base.where(CountryConfig.is_active.is_(True))

    total = (
        await db.execute(select(func.count()).select_from(base.subquery()))
    ).scalar() or 0

    rows = (
        await db.execute(
            base.order_by(CountryConfig.country_code)
            .offset((page - 1) * size)
            .limit(size)
        )
    ).scalars().all()

    return list(rows), total


async def update_country_config(
    db: AsyncSession, country_code: str, payload: CountryConfigUpdateRequest
) -> CountryConfig:
    config = await get_country_config(db, country_code)
    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(config, field, value)
    await db.flush()
    return config


async def create_country_config(
    db: AsyncSession,
    country_code: str,
    country_name: str | None = None,
    currency_code: str = "USD",
) -> CountryConfig:
    existing = await db.execute(
        select(CountryConfig).where(
            CountryConfig.country_code == country_code.upper()
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Country config already exists for '{country_code}'.",
        )
    config = CountryConfig(
        country_code=country_code.upper(),
        country_name=country_name,
        currency_code=currency_code.upper(),
    )
    db.add(config)
    await db.flush()
    return config


# ── Prohibited Items ────────────────────────────────────────────────────


async def add_prohibited_item(
    db: AsyncSession, payload: ProhibitedItemCreateRequest
) -> ProhibitedItem:
    item = ProhibitedItem(
        origin_country=payload.origin_country.upper(),
        destination_country=payload.destination_country.upper(),
        item_category=payload.item_category,
        item_description=payload.item_description,
        severity=payload.severity,
        regulation_reference=payload.regulation_reference,
    )
    db.add(item)
    await db.flush()
    return item


async def list_prohibited_items(
    db: AsyncSession,
    origin: str | None = None,
    destination: str | None = None,
    page: int = 1,
    size: int = 20,
) -> tuple[list[ProhibitedItem], int]:
    base = select(ProhibitedItem).where(ProhibitedItem.is_active.is_(True))
    if origin:
        base = base.where(ProhibitedItem.origin_country == origin.upper())
    if destination:
        base = base.where(ProhibitedItem.destination_country == destination.upper())

    total = (
        await db.execute(select(func.count()).select_from(base.subquery()))
    ).scalar() or 0

    rows = (
        await db.execute(
            base.order_by(ProhibitedItem.created_at.desc())
            .offset((page - 1) * size)
            .limit(size)
        )
    ).scalars().all()

    return list(rows), total


# ── Route Compliance ────────────────────────────────────────────────────


async def check_route_compliance(
    db: AsyncSession, origin_country: str, destination_country: str
) -> RouteComplianceCheck:
    origin = origin_country.upper()
    destination = destination_country.upper()

    prohibited = (
        await db.execute(
            select(ProhibitedItem).where(
                ProhibitedItem.is_active.is_(True),
                ProhibitedItem.origin_country == origin,
                ProhibitedItem.destination_country == destination,
            )
        )
    ).scalars().all()

    origin_cfg = (
        await db.execute(
            select(CountryConfig).where(CountryConfig.country_code == origin)
        )
    ).scalar_one_or_none()

    dest_cfg = (
        await db.execute(
            select(CountryConfig).where(CountryConfig.country_code == destination)
        )
    ).scalar_one_or_none()

    customs_required = False
    customs_guidance = None
    if dest_cfg and dest_cfg.requires_customs_declaration:
        customs_required = True
        customs_guidance = dest_cfg.customs_guidance

    has_banned = any(p.severity.value == "BANNED" for p in prohibited)

    from .schemas import ProhibitedItemResponse

    return RouteComplianceCheck(
        origin=origin,
        destination=destination,
        is_allowed=not has_banned,
        prohibited_items=[ProhibitedItemResponse.model_validate(p) for p in prohibited],
        customs_required=customs_required,
        customs_guidance=customs_guidance,
        tax_rate_origin_bps=origin_cfg.tax_rate_bps if origin_cfg else 0,
        tax_rate_destination_bps=dest_cfg.tax_rate_bps if dest_cfg else 0,
    )


# ── Wallets ─────────────────────────────────────────────────────────────


async def get_user_wallets(
    db: AsyncSession, user_id: UUID
) -> list[CurrencyWallet]:
    result = await db.execute(
        select(CurrencyWallet).where(CurrencyWallet.user_id == user_id)
    )
    return list(result.scalars().all())


async def create_wallet(
    db: AsyncSession, user_id: UUID, currency_code: str
) -> CurrencyWallet:
    existing = await db.execute(
        select(CurrencyWallet).where(
            CurrencyWallet.user_id == user_id,
            CurrencyWallet.currency_code == currency_code.upper(),
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Wallet already exists for currency '{currency_code}'.",
        )
    wallet = CurrencyWallet(
        user_id=user_id,
        currency_code=currency_code.upper(),
    )
    db.add(wallet)
    await db.flush()
    return wallet


async def topup_wallet(
    db: AsyncSession, wallet_id: UUID, user_id: UUID, amount_cents: int
) -> CurrencyWallet:
    result = await db.execute(
        select(CurrencyWallet).where(
            CurrencyWallet.id == wallet_id,
            CurrencyWallet.user_id == user_id,
        )
    )
    wallet = result.scalar_one_or_none()
    if wallet is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Wallet not found.",
        )
    wallet.balance_cents += amount_cents
    await db.flush()
    return wallet


# ── Currency Conversion ────────────────────────────────────────────────


async def convert_currency(
    db: AsyncSession,
    from_currency: str,
    to_currency: str,
    amount_cents: int,
) -> CurrencyConvertResponse:
    now = datetime.now(timezone.utc)
    result = await db.execute(
        select(CurrencyExchangeRate).where(
            CurrencyExchangeRate.from_currency == from_currency.upper(),
            CurrencyExchangeRate.to_currency == to_currency.upper(),
            CurrencyExchangeRate.valid_from <= now,
            and_(
                CurrencyExchangeRate.valid_to.is_(None)
                | (CurrencyExchangeRate.valid_to >= now)
            ),
        ).order_by(CurrencyExchangeRate.valid_from.desc())
    )
    rate_row = result.scalar_one_or_none()
    if rate_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No valid exchange rate found for {from_currency} -> {to_currency}.",
        )

    converted = math.floor(amount_cents * rate_row.rate)
    return CurrencyConvertResponse(
        from_currency=rate_row.from_currency,
        to_currency=rate_row.to_currency,
        from_amount_cents=amount_cents,
        to_amount_cents=converted,
        rate=rate_row.rate,
        rate_valid_until=rate_row.valid_to,
    )


# ── Exchange Rates ──────────────────────────────────────────────────────


async def set_exchange_rate(
    db: AsyncSession,
    from_currency: str,
    to_currency: str,
    rate: float,
) -> CurrencyExchangeRate:
    now = datetime.now(timezone.utc)

    current = await db.execute(
        select(CurrencyExchangeRate).where(
            CurrencyExchangeRate.from_currency == from_currency.upper(),
            CurrencyExchangeRate.to_currency == to_currency.upper(),
            CurrencyExchangeRate.valid_to.is_(None),
        )
    )
    for old_rate in current.scalars().all():
        old_rate.valid_to = now

    new_rate = CurrencyExchangeRate(
        from_currency=from_currency.upper(),
        to_currency=to_currency.upper(),
        rate=rate,
        valid_from=now,
    )
    db.add(new_rate)
    await db.flush()
    return new_rate


async def list_exchange_rates(
    db: AsyncSession,
) -> list[CurrencyExchangeRate]:
    now = datetime.now(timezone.utc)
    result = await db.execute(
        select(CurrencyExchangeRate).where(
            and_(
                CurrencyExchangeRate.valid_to.is_(None)
                | (CurrencyExchangeRate.valid_to >= now)
            )
        ).order_by(
            CurrencyExchangeRate.from_currency,
            CurrencyExchangeRate.to_currency,
        )
    )
    return list(result.scalars().all())
