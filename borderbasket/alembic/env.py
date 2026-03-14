import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from shared.models.base import Base

# Import all models so Alembic detects them
from services.user.models import User, UserDocument  # noqa: F401
from services.trip.models import Trip, TripDocument  # noqa: F401
from services.request.models import DeliveryRequest, RequestPhoto, Match, Negotiation  # noqa: F401
from services.escrow.models import EscrowAccount, Transaction  # noqa: F401
from services.handoff.models import Handoff, HandoffEvidence, GPSLog  # noqa: F401
from services.notification.models import Notification, NotificationPreference, NotificationTemplate  # noqa: F401
from services.rating.models import Rating  # noqa: F401

# Phase 2 models
from services.verification.models import FlightVerification, ReceiptVerification  # noqa: F401
from services.chat.models import ChatRoom, ChatMessage, ChatViolation  # noqa: F401
from services.dispute.models import Dispute, DisputeEvidence  # noqa: F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
