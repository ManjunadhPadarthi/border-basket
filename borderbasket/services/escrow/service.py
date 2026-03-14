import logging
import math
from datetime import datetime, timezone
from uuid import UUID

import stripe
from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.audit import AuditAction, audit
from shared.config import get_settings
from shared.events.kafka import get_producer
from shared.schemas.common import PaginationParams
from shared.schemas.events import EscrowLockedEvent, EscrowReleasedEvent
from services.user.models import TrustTier

from .models import (
    EscrowAccount,
    EscrowStatus,
    Transaction,
    TransactionStatus,
    TransactionType,
)
from .schemas import EscrowCreateRequest

settings = get_settings()
stripe.api_key = settings.STRIPE_SECRET_KEY

logger = logging.getLogger(__name__)

PLATFORM_FEE_RATE_BASE = 0.10
PLATFORM_FEE_RATE_NEW = 0.15


def calculate_platform_fee(
    item_cost_cents: int, delivery_fee_cents: int, trust_tier: TrustTier
) -> int:
    subtotal = item_cost_cents + delivery_fee_cents
    if trust_tier == TrustTier.NEW:
        rate = PLATFORM_FEE_RATE_NEW
    else:
        rate = PLATFORM_FEE_RATE_BASE
    return math.ceil(subtotal * rate)


def get_transaction_limit(trust_tier: TrustTier) -> int:
    limits = {
        TrustTier.NEW: 300_00,
        TrustTier.VERIFIED: 1_000_00,
        TrustTier.TRUSTED: 1_000_000_00,
        TrustTier.ELITE: 1_000_000_00,
    }
    return limits.get(trust_tier, 300_00)


async def create_escrow(
    db: AsyncSession,
    payload: EscrowCreateRequest,
    requester_trust_tier: TrustTier,
) -> EscrowAccount:
    platform_fee = calculate_platform_fee(
        payload.item_cost_cents, payload.delivery_fee_cents, requester_trust_tier
    )
    total = payload.item_cost_cents + payload.delivery_fee_cents + platform_fee

    limit = get_transaction_limit(requester_trust_tier)
    if total > limit:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Transaction total {total} cents exceeds the limit "
                f"of {limit} cents for trust tier {requester_trust_tier.value}."
            ),
        )

    try:
        intent = stripe.PaymentIntent.create(
            amount=total,
            currency=payload.currency,
            metadata={
                "transaction_id": str(payload.transaction_id),
                "requester_id": str(payload.requester_id),
                "traveler_id": str(payload.traveler_id),
            },
            capture_method="manual",
        )
    except stripe.error.StripeError as e:
        logger.exception("Stripe PaymentIntent creation failed")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Payment provider error: {e.user_message or str(e)}",
        ) from e

    escrow = EscrowAccount(
        transaction_id=payload.transaction_id,
        requester_id=payload.requester_id,
        traveler_id=payload.traveler_id,
        item_cost_cents=payload.item_cost_cents,
        delivery_fee_cents=payload.delivery_fee_cents,
        platform_fee_cents=platform_fee,
        total_amount_cents=total,
        currency=payload.currency,
        status=EscrowStatus.LOCKED,
        stripe_payment_intent_id=intent.id,
    )
    db.add(escrow)

    charge_txn = Transaction(
        escrow_id=escrow.id,
        type=TransactionType.CHARGE,
        amount_cents=total,
        currency=payload.currency,
        status=TransactionStatus.COMPLETED,
        stripe_id=intent.id,
        description="Initial escrow charge",
    )
    db.add(charge_txn)
    await db.flush()

    try:
        producer = await get_producer()
        await producer.publish(
            "escrow.events",
            EscrowLockedEvent(
                timestamp=datetime.now(timezone.utc),
                escrow_id=escrow.id,
                transaction_id=escrow.transaction_id,
                amount_cents=total,
                currency=escrow.currency,
            ),
        )
    except Exception:
        logger.exception("Failed to publish EscrowLockedEvent")

    await audit(
        db,
        action=AuditAction.ESCROW_CREATED,
        user_id=payload.requester_id,
        resource_type="escrow",
        resource_id=escrow.id,
        detail=f"amount={escrow.total_amount_cents}c",
    )
    await audit(
        db,
        action=AuditAction.ESCROW_LOCKED,
        user_id=payload.requester_id,
        resource_type="escrow",
        resource_id=escrow.id,
    )
    return escrow


async def release_escrow(db: AsyncSession, escrow_id: UUID) -> EscrowAccount:
    escrow = await _get_escrow_or_404(db, escrow_id)

    if escrow.status != EscrowStatus.LOCKED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot release escrow in status {escrow.status.value}.",
        )

    payout_amount = escrow.item_cost_cents + escrow.delivery_fee_cents

    try:
        transfer = stripe.Transfer.create(
            amount=payout_amount,
            currency=escrow.currency,
            destination="placeholder_connected_account",
            transfer_group=str(escrow.transaction_id),
            metadata={"escrow_id": str(escrow.id)},
        )
    except stripe.error.StripeError as e:
        logger.exception("Stripe Transfer failed for escrow %s", escrow_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Payment provider error: {e.user_message or str(e)}",
        ) from e

    escrow.status = EscrowStatus.RELEASED
    escrow.stripe_transfer_id = transfer.id

    release_txn = Transaction(
        escrow_id=escrow.id,
        type=TransactionType.RELEASE,
        amount_cents=payout_amount,
        currency=escrow.currency,
        status=TransactionStatus.COMPLETED,
        stripe_id=transfer.id,
        description="Funds released to traveler",
    )
    db.add(release_txn)

    commission_txn = Transaction(
        escrow_id=escrow.id,
        type=TransactionType.COMMISSION,
        amount_cents=escrow.platform_fee_cents,
        currency=escrow.currency,
        status=TransactionStatus.COMPLETED,
        description="Platform commission retained",
    )
    db.add(commission_txn)
    await db.flush()

    try:
        producer = await get_producer()
        await producer.publish(
            "escrow.events",
            EscrowReleasedEvent(
                timestamp=datetime.now(timezone.utc),
                escrow_id=escrow.id,
                transaction_id=escrow.transaction_id,
            ),
        )
    except Exception:
        logger.exception("Failed to publish EscrowReleasedEvent")

    await audit(
        db,
        action=AuditAction.ESCROW_RELEASED,
        user_id=escrow.traveler_id,
        resource_type="escrow",
        resource_id=escrow.id,
    )
    return escrow


async def refund_escrow(
    db: AsyncSession, escrow_id: UUID, reason: str | None = None
) -> EscrowAccount:
    escrow = await _get_escrow_or_404(db, escrow_id)

    if escrow.status not in (EscrowStatus.LOCKED, EscrowStatus.FROZEN):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot refund escrow in status {escrow.status.value}.",
        )

    try:
        refund = stripe.Refund.create(
            payment_intent=escrow.stripe_payment_intent_id,
            metadata={"escrow_id": str(escrow.id), "reason": reason or ""},
        )
    except stripe.error.StripeError as e:
        logger.exception("Stripe Refund failed for escrow %s", escrow_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Payment provider error: {e.user_message or str(e)}",
        ) from e

    escrow.status = EscrowStatus.REFUNDED

    refund_txn = Transaction(
        escrow_id=escrow.id,
        type=TransactionType.REFUND,
        amount_cents=escrow.total_amount_cents,
        currency=escrow.currency,
        status=TransactionStatus.COMPLETED,
        stripe_id=refund.id,
        description=reason or "Full refund to requester",
    )
    db.add(refund_txn)
    await db.flush()

    await audit(
        db,
        action=AuditAction.ESCROW_REFUNDED,
        user_id=escrow.requester_id,
        resource_type="escrow",
        resource_id=escrow.id,
    )
    return escrow


async def freeze_escrow(db: AsyncSession, escrow_id: UUID) -> EscrowAccount:
    escrow = await _get_escrow_or_404(db, escrow_id)

    if escrow.status != EscrowStatus.LOCKED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot freeze escrow in status {escrow.status.value}.",
        )

    escrow.status = EscrowStatus.FROZEN

    freeze_txn = Transaction(
        escrow_id=escrow.id,
        type=TransactionType.FREEZE,
        amount_cents=0,
        currency=escrow.currency,
        status=TransactionStatus.COMPLETED,
        description="Escrow frozen due to dispute",
    )
    db.add(freeze_txn)
    await db.flush()

    return escrow


async def get_escrow_by_id(db: AsyncSession, escrow_id: UUID) -> EscrowAccount:
    return await _get_escrow_or_404(db, escrow_id)


async def get_escrow_by_transaction_id(
    db: AsyncSession, transaction_id: UUID
) -> EscrowAccount:
    result = await db.execute(
        select(EscrowAccount).where(EscrowAccount.transaction_id == transaction_id)
    )
    escrow = result.scalar_one_or_none()
    if escrow is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Escrow not found for this transaction.",
        )
    return escrow


async def get_user_transactions(
    db: AsyncSession, user_id: UUID, pagination: PaginationParams
) -> tuple[list[Transaction], int]:
    base_filter = (
        select(EscrowAccount.id)
        .where(
            (EscrowAccount.requester_id == user_id)
            | (EscrowAccount.traveler_id == user_id)
        )
    )

    count_q = select(func.count()).select_from(Transaction).where(
        Transaction.escrow_id.in_(base_filter)
    )
    total = (await db.execute(count_q)).scalar() or 0

    rows_q = (
        select(Transaction)
        .where(Transaction.escrow_id.in_(base_filter))
        .order_by(Transaction.created_at.desc())
        .offset(pagination.offset)
        .limit(pagination.size)
    )
    rows = (await db.execute(rows_q)).scalars().all()

    return list(rows), total


async def handle_stripe_webhook(payload: bytes, sig_header: str) -> dict:
    try:
        event = stripe.Webhook.construct_event(
            payload, sig_header, settings.STRIPE_WEBHOOK_SECRET
        )
    except stripe.error.SignatureVerificationError as e:
        logger.warning("Stripe webhook signature verification failed: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid webhook signature.",
        ) from e
    except ValueError as e:
        logger.warning("Invalid Stripe webhook payload: %s", e)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid payload.",
        ) from e

    event_type = event["type"]
    data_object = event["data"]["object"]

    if event_type == "payment_intent.succeeded":
        logger.info(
            "PaymentIntent succeeded: %s", data_object.get("id")
        )
    elif event_type == "payment_intent.payment_failed":
        logger.warning(
            "PaymentIntent failed: %s – %s",
            data_object.get("id"),
            data_object.get("last_payment_error", {}).get("message", "unknown"),
        )
    else:
        logger.info("Unhandled Stripe event type: %s", event_type)

    return {"status": "ok", "event_type": event_type}


async def _get_escrow_or_404(db: AsyncSession, escrow_id: UUID) -> EscrowAccount:
    result = await db.execute(
        select(EscrowAccount).where(EscrowAccount.id == escrow_id)
    )
    escrow = result.scalar_one_or_none()
    if escrow is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Escrow account not found.",
        )
    return escrow
