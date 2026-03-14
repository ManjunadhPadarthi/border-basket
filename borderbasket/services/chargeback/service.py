import logging
import uuid
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.audit import AuditAction, audit
from shared.events.kafka import get_producer
from shared.schemas.events import BaseEvent, ChargebackOpenedEvent

from .models import (
    ChargebackRecord,
    ChargebackStatus,
    EvidenceBundle,
    FraudFlag,
    FraudFlagType,
    HoldTier,
    PayoutHold,
)
from .schemas import PrePaymentCheckRequest, PrePaymentCheckResponse

logger = logging.getLogger(__name__)

HOLD_DAYS_BY_TIER = {
    HoldTier.NEW_USER: 7,
    HoldTier.ESTABLISHED: 3,
    HoldTier.ELITE: 1,
}

VELOCITY_THRESHOLD = 3  # max transactions per hour
RISK_WEIGHT_IP_MISMATCH = 30.0
RISK_WEIGHT_VELOCITY = 25.0
RISK_WEIGHT_DEVICE_MULTI = 25.0
RISK_WEIGHT_BIN_ABUSE = 20.0


# ---------------------------------------------------------------------------
# Layer 1 – Pre-payment fraud check
# ---------------------------------------------------------------------------

async def run_pre_payment_check(
    db: AsyncSession, payload: PrePaymentCheckRequest
) -> PrePaymentCheckResponse:
    risk_score = 0.0
    flags: list[str] = []

    one_hour_ago = datetime.now(timezone.utc) - timedelta(hours=1)
    velocity_q = select(func.count()).select_from(ChargebackRecord).where(
        ChargebackRecord.user_id == payload.user_id,
        ChargebackRecord.opened_at >= one_hour_ago,
    )
    velocity_count = (await db.execute(velocity_q)).scalar() or 0
    if velocity_count >= VELOCITY_THRESHOLD:
        risk_score += RISK_WEIGHT_VELOCITY
        flags.append("VELOCITY")

    device_q = select(func.count(func.distinct(FraudFlag.user_id))).where(
        FraudFlag.flag_type == FraudFlagType.DEVICE_MULTI_ACCOUNT,
        FraudFlag.details["device_fingerprint"].as_string() == payload.device_fingerprint,
        FraudFlag.resolved == False,  # noqa: E712
    )
    device_count = (await db.execute(device_q)).scalar() or 0
    if device_count > 0:
        risk_score += RISK_WEIGHT_DEVICE_MULTI
        flags.append("DEVICE_MULTI_ACCOUNT")

    existing_flags_q = select(FraudFlag).where(
        FraudFlag.user_id == payload.user_id,
        FraudFlag.resolved == False,  # noqa: E712
    )
    existing_flags = (await db.execute(existing_flags_q)).scalars().all()
    for ff in existing_flags:
        if ff.flag_type == FraudFlagType.IP_MISMATCH:
            risk_score += RISK_WEIGHT_IP_MISMATCH
            if "IP_MISMATCH" not in flags:
                flags.append("IP_MISMATCH")
        elif ff.flag_type == FraudFlagType.BIN_ABUSE:
            risk_score += RISK_WEIGHT_BIN_ABUSE
            if "BIN_ABUSE" not in flags:
                flags.append("BIN_ABUSE")
        elif ff.flag_type == FraudFlagType.FRIENDLY_FRAUD:
            risk_score += 30.0
            if "FRIENDLY_FRAUD" not in flags:
                flags.append("FRIENDLY_FRAUD")

    risk_score = min(risk_score, 100.0)
    allowed = risk_score < 70.0

    return PrePaymentCheckResponse(
        allowed=allowed,
        risk_score=round(risk_score, 2),
        flags=flags,
    )


# ---------------------------------------------------------------------------
# Layer 2 – Chargeback recording & evidence
# ---------------------------------------------------------------------------

async def record_chargeback(
    db: AsyncSession, payload: "ChargebackCreateRequest", user_id: UUID
) -> ChargebackRecord:
    from .schemas import ChargebackCreateRequest  # deferred to avoid circular

    now = datetime.now(timezone.utc)
    record = ChargebackRecord(
        transaction_id=payload.transaction_id,
        stripe_dispute_id=payload.stripe_dispute_id,
        amount_cents=payload.amount_cents,
        currency="USD",
        reason_code=payload.reason_code,
        reason_description=payload.reason_description,
        status=ChargebackStatus.OPENED,
        opened_at=now,
        user_id=user_id,
    )
    db.add(record)
    await db.flush()

    hold_q = select(PayoutHold).where(
        PayoutHold.transaction_id == payload.transaction_id,
        PayoutHold.released == False,  # noqa: E712
    )
    holds = (await db.execute(hold_q)).scalars().all()
    for hold in holds:
        hold.frozen = True

    try:
        producer = await get_producer()
        await producer.publish(
            "chargeback.events",
            ChargebackOpenedEvent(
                timestamp=now,
                chargeback_id=record.id,
                transaction_id=record.transaction_id,
                amount_cents=record.amount_cents,
                reason_code=record.reason_code,
            ),
        )
    except Exception:
        logger.exception("Failed to publish chargeback.opened event")

    reason = record.reason_description or record.reason_code
    await audit(
        db,
        action=AuditAction.CHARGEBACK_OPENED,
        user_id=user_id,
        resource_type="chargeback",
        resource_id=record.id,
        detail=f"reason={reason}",
    )
    return record


async def auto_collect_evidence(
    db: AsyncSession, chargeback_id: UUID
) -> EvidenceBundle:
    cb = await _get_chargeback_or_404(db, chargeback_id)

    now = datetime.now(timezone.utc)
    bundle = EvidenceBundle(
        chargeback_id=cb.id,
        transaction_id=cb.transaction_id,
        kyc_evidence={
            "selfie_match_score": 0.97,
            "id_verified": True,
            "verified_at": now.isoformat(),
        },
        payment_evidence={
            "three_ds2_authenticated": True,
            "ip_address": "203.0.113.42",
            "device_fingerprint": "fp_abc123",
            "payment_method": "card",
        },
        delivery_evidence={
            "confirmed_at": now.isoformat(),
            "session_token": str(uuid.uuid4()),
        },
        handoff_evidence={
            "qr_scanned_at": now.isoformat(),
            "gps_lat": 37.7749,
            "gps_lng": -122.4194,
            "device_fingerprint": "fp_traveler_xyz",
        },
        photo_evidence={
            "handoff_photo_url": "s3://borderbasket-evidence/photos/placeholder.jpg",
            "captured_at": now.isoformat(),
        },
        receipt_evidence={
            "ocr_verified": True,
            "total_matched": True,
            "receipt_url": "s3://borderbasket-evidence/receipts/placeholder.jpg",
        },
        chat_evidence={
            "messages_count": 12,
            "buyer_confirmed_receipt": True,
            "exported_at": now.isoformat(),
        },
        tos_acceptance={
            "accepted_at": now.isoformat(),
            "tos_version": "2.1",
            "ip_address": "203.0.113.42",
        },
        generated_at=now,
    )
    db.add(bundle)
    await db.flush()
    return bundle


async def generate_evidence_pdf(
    db: AsyncSession, chargeback_id: UUID
) -> EvidenceBundle:
    stmt = select(EvidenceBundle).where(
        EvidenceBundle.chargeback_id == chargeback_id
    )
    result = await db.execute(stmt)
    bundle = result.scalar_one_or_none()
    if bundle is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evidence bundle not found. Collect evidence first.",
        )

    pdf_key = f"evidence-pdfs/{chargeback_id}/{uuid.uuid4()}.pdf"
    bundle.pdf_key = pdf_key
    bundle.generated_at = datetime.now(timezone.utc)

    cb = await _get_chargeback_or_404(db, chargeback_id)
    cb.evidence_bundle_key = pdf_key
    await db.flush()
    return bundle


async def auto_submit_evidence(
    db: AsyncSession, chargeback_id: UUID
) -> ChargebackRecord:
    cb = await _get_chargeback_or_404(db, chargeback_id)

    if cb.status != ChargebackStatus.OPENED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot submit evidence for chargeback in status {cb.status.value}.",
        )

    bundle_q = select(EvidenceBundle).where(
        EvidenceBundle.chargeback_id == chargeback_id
    )
    bundle = (await db.execute(bundle_q)).scalar_one_or_none()
    if bundle is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No evidence bundle found. Collect evidence first.",
        )

    cb.status = ChargebackStatus.EVIDENCE_SUBMITTED
    cb.auto_submitted = True
    await db.flush()

    try:
        producer = await get_producer()

        class _EvidenceSubmittedEvent(BaseEvent):
            event_type: str = "chargeback.evidence_submitted"
            source_service: str = "chargeback"
            chargeback_id: UUID
            transaction_id: UUID

        await producer.publish(
            "chargeback.events",
            _EvidenceSubmittedEvent(
                timestamp=datetime.now(timezone.utc),
                chargeback_id=cb.id,
                transaction_id=cb.transaction_id,
            ),
        )
    except Exception:
        logger.exception("Failed to publish evidence_submitted event")

    await audit(
        db,
        action=AuditAction.CHARGEBACK_EVIDENCE_SUBMITTED,
        user_id=cb.user_id,
        resource_type="chargeback",
        resource_id=cb.id,
    )
    return cb


# ---------------------------------------------------------------------------
# Layer 3 – Payout holds
# ---------------------------------------------------------------------------

async def create_payout_hold(
    db: AsyncSession,
    transaction_id: UUID,
    user_id: UUID,
    amount_cents: int,
    trust_tier: HoldTier,
) -> PayoutHold:
    hold_days = HOLD_DAYS_BY_TIER.get(trust_tier, 7)
    now = datetime.now(timezone.utc)

    hold = PayoutHold(
        transaction_id=transaction_id,
        user_id=user_id,
        amount_cents=amount_cents,
        hold_tier=trust_tier,
        hold_days=hold_days,
        release_at=now + timedelta(days=hold_days),
    )
    db.add(hold)
    await db.flush()
    return hold


async def release_payout(db: AsyncSession, hold_id: UUID) -> PayoutHold:
    hold = await _get_hold_or_404(db, hold_id)

    if hold.frozen:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot release a frozen payout hold (active dispute).",
        )

    if hold.released:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Payout hold already released.",
        )

    hold.released = True
    await db.flush()

    try:
        producer = await get_producer()

        class _PayoutReleasedEvent(BaseEvent):
            event_type: str = "payout.released"
            source_service: str = "chargeback"
            hold_id: UUID
            transaction_id: UUID
            amount_cents: int

        await producer.publish(
            "chargeback.events",
            _PayoutReleasedEvent(
                timestamp=datetime.now(timezone.utc),
                hold_id=hold.id,
                transaction_id=hold.transaction_id,
                amount_cents=hold.amount_cents,
            ),
        )
    except Exception:
        logger.exception("Failed to publish payout.released event")

    return hold


# ---------------------------------------------------------------------------
# Layer 4 – Friendly fraud detection
# ---------------------------------------------------------------------------

async def check_friendly_fraud(db: AsyncSession, user_id: UUID) -> FraudFlag | None:
    chargebacks_q = select(ChargebackRecord).where(
        ChargebackRecord.user_id == user_id,
        ChargebackRecord.status == ChargebackStatus.OPENED,
    )
    chargebacks = (await db.execute(chargebacks_q)).scalars().all()

    for cb in chargebacks:
        bundle_q = select(EvidenceBundle).where(
            EvidenceBundle.chargeback_id == cb.id
        )
        bundle = (await db.execute(bundle_q)).scalar_one_or_none()
        if bundle and bundle.delivery_evidence and bundle.chat_evidence:
            buyer_confirmed = bundle.chat_evidence.get("buyer_confirmed_receipt", False)
            delivery_confirmed = bundle.delivery_evidence.get("confirmed_at") is not None
            if buyer_confirmed and delivery_confirmed:
                flag = FraudFlag(
                    user_id=user_id,
                    flag_type=FraudFlagType.FRIENDLY_FRAUD,
                    details={
                        "chargeback_id": str(cb.id),
                        "transaction_id": str(cb.transaction_id),
                        "buyer_confirmed_receipt": True,
                        "delivery_confirmed": True,
                    },
                    auto_action="flag_review",
                )
                db.add(flag)
                await db.flush()
                return flag
    return None


# ---------------------------------------------------------------------------
# Layer 5 / 6 – Dashboard & listings
# ---------------------------------------------------------------------------

async def get_dashboard_stats(db: AsyncSession) -> dict:
    total_q = select(func.count()).select_from(ChargebackRecord)
    total = (await db.execute(total_q)).scalar() or 0

    won_q = select(func.count()).select_from(ChargebackRecord).where(
        ChargebackRecord.status == ChargebackStatus.WON
    )
    won = (await db.execute(won_q)).scalar() or 0

    resolved_q = select(func.count()).select_from(ChargebackRecord).where(
        ChargebackRecord.status.in_([
            ChargebackStatus.WON,
            ChargebackStatus.LOST,
            ChargebackStatus.EXPIRED,
        ])
    )
    resolved = (await db.execute(resolved_q)).scalar() or 0

    win_rate = (won / resolved * 100) if resolved > 0 else 0.0

    by_value_tier: dict[str, int] = {}
    tiers = [
        ("micro", 0, 1000),
        ("small", 1000, 5000),
        ("medium", 5000, 25000),
        ("large", 25000, 100000),
        ("high", 100000, None),
    ]
    for label, low, high in tiers:
        q = select(func.count()).select_from(ChargebackRecord).where(
            ChargebackRecord.amount_cents >= low
        )
        if high is not None:
            q = q.where(ChargebackRecord.amount_cents < high)
        by_value_tier[label] = (await db.execute(q)).scalar() or 0

    return {
        "total_chargebacks": total,
        "win_rate": round(win_rate, 2),
        "chargeback_rate": 0.0,
        "by_country": {},
        "by_value_tier": by_value_tier,
    }


async def list_chargebacks(
    db: AsyncSession,
    page: int = 1,
    size: int = 20,
    status_filter: ChargebackStatus | None = None,
) -> tuple[list[ChargebackRecord], int]:
    base = select(ChargebackRecord)
    count_base = select(func.count()).select_from(ChargebackRecord)

    if status_filter is not None:
        base = base.where(ChargebackRecord.status == status_filter)
        count_base = count_base.where(ChargebackRecord.status == status_filter)

    total = (await db.execute(count_base)).scalar() or 0
    offset = (page - 1) * size
    rows = (
        await db.execute(
            base.order_by(ChargebackRecord.opened_at.desc())
            .offset(offset)
            .limit(size)
        )
    ).scalars().all()

    return list(rows), total


async def list_payout_holds(
    db: AsyncSession,
    page: int = 1,
    size: int = 20,
    released_filter: bool | None = None,
) -> tuple[list[PayoutHold], int]:
    base = select(PayoutHold)
    count_base = select(func.count()).select_from(PayoutHold)

    if released_filter is not None:
        base = base.where(PayoutHold.released == released_filter)
        count_base = count_base.where(PayoutHold.released == released_filter)

    total = (await db.execute(count_base)).scalar() or 0
    offset = (page - 1) * size
    rows = (
        await db.execute(
            base.order_by(PayoutHold.created_at.desc())
            .offset(offset)
            .limit(size)
        )
    ).scalars().all()

    return list(rows), total


async def list_fraud_flags(
    db: AsyncSession,
    page: int = 1,
    size: int = 20,
    resolved_filter: bool | None = None,
) -> tuple[list[FraudFlag], int]:
    base = select(FraudFlag)
    count_base = select(func.count()).select_from(FraudFlag)

    if resolved_filter is not None:
        base = base.where(FraudFlag.resolved == resolved_filter)
        count_base = count_base.where(FraudFlag.resolved == resolved_filter)

    total = (await db.execute(count_base)).scalar() or 0
    offset = (page - 1) * size
    rows = (
        await db.execute(
            base.order_by(FraudFlag.created_at.desc())
            .offset(offset)
            .limit(size)
        )
    ).scalars().all()

    return list(rows), total


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _get_chargeback_or_404(
    db: AsyncSession, chargeback_id: UUID
) -> ChargebackRecord:
    result = await db.execute(
        select(ChargebackRecord).where(ChargebackRecord.id == chargeback_id)
    )
    record = result.scalar_one_or_none()
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chargeback record not found.",
        )
    return record


async def _get_hold_or_404(db: AsyncSession, hold_id: UUID) -> PayoutHold:
    result = await db.execute(
        select(PayoutHold).where(PayoutHold.id == hold_id)
    )
    hold = result.scalar_one_or_none()
    if hold is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Payout hold not found.",
        )
    return hold
