import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, Float, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from shared.models.base import UUID, Base, TimestampMixin


class ProhibitedSeverity(str, enum.Enum):
    BANNED = "BANNED"
    RESTRICTED = "RESTRICTED"
    REQUIRES_PERMIT = "REQUIRES_PERMIT"


class CountryConfig(Base, TimestampMixin):
    __tablename__ = "country_configs"

    country_code: Mapped[str] = mapped_column(
        String(3), unique=True, nullable=False, index=True
    )
    country_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    currency_code: Mapped[str] = mapped_column(
        String(3), nullable=False, default="USD"
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    compliance_rules: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    tax_rate_bps: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    local_payment_methods: Mapped[list | None] = mapped_column(JSON, nullable=True)
    max_transaction_cents: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1_000_000
    )
    requires_customs_declaration: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    customs_guidance: Mapped[str | None] = mapped_column(Text, nullable=True)


class ProhibitedItem(Base, TimestampMixin):
    __tablename__ = "prohibited_items"

    origin_country: Mapped[str] = mapped_column(
        String(3), nullable=False, index=True
    )
    destination_country: Mapped[str] = mapped_column(
        String(3), nullable=False, index=True
    )
    item_category: Mapped[str] = mapped_column(String(100), nullable=False)
    item_description: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[ProhibitedSeverity] = mapped_column(
        Enum(
            ProhibitedSeverity,
            name="prohibited_severity_enum",
            create_constraint=True,
        ),
        nullable=False,
        default=ProhibitedSeverity.BANNED,
        server_default=ProhibitedSeverity.BANNED.value,
    )
    regulation_reference: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class CurrencyWallet(Base, TimestampMixin):
    __tablename__ = "currency_wallets"

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(), nullable=False, index=True)
    currency_code: Mapped[str] = mapped_column(String(3), nullable=False)
    balance_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class CurrencyExchangeRate(Base, TimestampMixin):
    __tablename__ = "currency_exchange_rates"

    from_currency: Mapped[str] = mapped_column(
        String(3), nullable=False, index=True
    )
    to_currency: Mapped[str] = mapped_column(
        String(3), nullable=False, index=True
    )
    rate: Mapped[float] = mapped_column(Float, nullable=False)
    source: Mapped[str] = mapped_column(
        String(100), nullable=False, default="platform"
    )
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    valid_to: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
