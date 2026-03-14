import logging
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.audit import AuditAction, audit
from shared.events.kafka import get_producer
from shared.s3 import upload_file
from shared.schemas.events import DisputeFiledEvent, DisputeResolvedEvent
from services.user.models import User

from .auto_review import auto_review_dispute
from .models import (
    Dispute,
    DisputeEvidence,
    DisputeEvidenceType,
    DisputeReason,
    DisputeResolution,
    DisputeStatus,
)
from .schemas import DisputeCreateRequest, DisputeResponse

logger = logging.getLogger(__name__)

EVIDENCE_DEADLINE_HOURS = 48
APPEAL_DEADLINE_HOURS = 72


async def file_dispute(
    db: AsyncSession,
    filed_by_id: uuid.UUID,
    data: DisputeCreateRequest,
) -> Dispute:
    existing = await db.execute(
        select(Dispute).where(
            Dispute.transaction_id == data.transaction_id,
            Dispute.filed_by_id == filed_by_id,
            Dispute.status.notin_([
                DisputeStatus.RESOLVED,
                DisputeStatus.APPEAL_RESOLVED,
            ]),
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An active dispute already exists for this transaction.",
        )

    now = datetime.now(timezone.utc)
    dispute = Dispute(
        transaction_id=data.transaction_id,
        filed_by_id=filed_by_id,
        against_id=data.against_id,
        reason=data.reason,
        description=data.description,
        status=DisputeStatus.FILED,
        evidence_deadline=now + timedelta(hours=EVIDENCE_DEADLINE_HOURS),
    )
    db.add(dispute)
    await db.flush()

    try:
        producer = await get_producer()
        await producer.publish(
            "dispute-events",
            DisputeFiledEvent(
                timestamp=now,
                handoff_id=dispute.id,
                transaction_id=dispute.transaction_id,
                filed_by=filed_by_id,
                reason=dispute.reason.value,
            ),
        )
    except Exception:
        logger.exception("Failed to publish DisputeFiledEvent")

    await audit(
        db,
        action=AuditAction.DISPUTE_FILED,
        user_id=filed_by_id,
        resource_type="dispute",
        resource_id=dispute.id,
        detail=f"type={dispute.reason}",
    )
    return dispute


async def submit_evidence(
    db: AsyncSession,
    dispute_id: uuid.UUID,
    user_id: uuid.UUID,
    evidence_type: DisputeEvidenceType,
    content: str | None = None,
    file_bytes: bytes | None = None,
    filename: str | None = None,
    content_type: str | None = None,
) -> DisputeEvidence:
    dispute = await _get_dispute_or_404(db, dispute_id)

    now = datetime.now(timezone.utc)
    if now > dispute.evidence_deadline:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Evidence submission deadline has passed.",
        )

    if dispute.status in (
        DisputeStatus.RESOLVED,
        DisputeStatus.APPEAL_RESOLVED,
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot submit evidence for a resolved dispute.",
        )

    s3_key: str | None = None
    if file_bytes and filename:
        s3_key = await upload_file(
            data=file_bytes,
            filename=filename,
            content_type=content_type or "application/octet-stream",
            folder="disputes/evidence",
        )

    evidence = DisputeEvidence(
        dispute_id=dispute_id,
        submitted_by_id=user_id,
        evidence_type=evidence_type,
        s3_key=s3_key,
        content=content,
        is_auto_collected=False,
    )
    db.add(evidence)
    await db.flush()

    if dispute.status == DisputeStatus.FILED:
        dispute.status = DisputeStatus.EVIDENCE_COLLECTION
        await db.flush()

    return evidence


async def auto_collect_evidence(
    db: AsyncSession,
    dispute_id: uuid.UUID,
) -> list[DisputeEvidence]:
    """Gather evidence automatically from system records."""
    dispute = await _get_dispute_or_404(db, dispute_id)
    collected: list[DisputeEvidence] = []

    auto_sources = [
        (DisputeEvidenceType.CHAT_LOG, f"Auto-collected chat logs for transaction {dispute.transaction_id}"),
        (DisputeEvidenceType.TRANSACTION_HISTORY, f"Auto-collected transaction history for {dispute.transaction_id}"),
        (DisputeEvidenceType.TRUST_SCORE_RECORD, f"Auto-collected trust score records for parties"),
    ]

    if dispute.reason in (
        DisputeReason.TRAVELER_NO_SHOW,
        DisputeReason.REQUESTER_NO_SHOW,
    ):
        auto_sources.append(
            (DisputeEvidenceType.GPS_PROOF, f"Auto-collected GPS logs for transaction {dispute.transaction_id}")
        )

    if dispute.reason in (
        DisputeReason.ITEM_NOT_RECEIVED,
        DisputeReason.DAMAGED_ITEM,
    ):
        auto_sources.append(
            (DisputeEvidenceType.HANDOFF_PHOTO, f"Auto-collected handoff photos for transaction {dispute.transaction_id}")
        )
        auto_sources.append(
            (DisputeEvidenceType.QR_SCAN_LOG, f"Auto-collected QR scan logs for transaction {dispute.transaction_id}")
        )

    if dispute.reason == DisputeReason.WRONG_ITEM:
        auto_sources.append(
            (DisputeEvidenceType.RECEIPT, f"Auto-collected receipt for transaction {dispute.transaction_id}")
        )

    auto_sources.append(
        (DisputeEvidenceType.FLIGHT_RECORD, f"Auto-collected flight records for transaction {dispute.transaction_id}")
    )

    for etype, text_content in auto_sources:
        evidence = DisputeEvidence(
            dispute_id=dispute_id,
            submitted_by_id=dispute.filed_by_id,
            evidence_type=etype,
            content=text_content,
            is_auto_collected=True,
        )
        db.add(evidence)
        collected.append(evidence)

    await db.flush()

    if dispute.status in (DisputeStatus.FILED, DisputeStatus.EVIDENCE_COLLECTION):
        dispute.status = DisputeStatus.EVIDENCE_COLLECTION
        await db.flush()

    return collected


async def run_auto_review(
    db: AsyncSession,
    dispute_id: uuid.UUID,
) -> Dispute:
    dispute = await _get_dispute_or_404(db, dispute_id)

    dispute.status = DisputeStatus.AI_REVIEW
    await db.flush()

    evidence_result = await db.execute(
        select(DisputeEvidence).where(DisputeEvidence.dispute_id == dispute_id)
    )
    evidence_list = list(evidence_result.scalars().all())

    can_resolve, suggestion, reason = await auto_review_dispute(dispute, evidence_list)

    now = datetime.now(timezone.utc)
    if can_resolve:
        resolution = DisputeResolution(suggestion)
        dispute.status = DisputeStatus.RESOLVED
        dispute.resolution = resolution
        dispute.resolved_at = now
        dispute.resolved_by = "ai"
        await db.flush()

        try:
            producer = await get_producer()
            await producer.publish(
                "dispute-events",
                DisputeResolvedEvent(
                    timestamp=now,
                    dispute_id=dispute.id,
                    transaction_id=dispute.transaction_id,
                    resolution=resolution.value,
                    refund_amount_cents=dispute.refund_amount_cents,
                ),
            )
        except Exception:
            logger.exception("Failed to publish DisputeResolvedEvent")
        await audit(
            db,
            action=AuditAction.DISPUTE_RESOLVED,
            user_id=None,
            resource_type="dispute",
            resource_id=dispute.id,
            detail=f"resolution={dispute.resolution}",
        )
    else:
        dispute.status = DisputeStatus.HUMAN_REVIEW
        await db.flush()

    return dispute


async def resolve_dispute(
    db: AsyncSession,
    dispute_id: uuid.UUID,
    resolver_id: str,
    resolution: DisputeResolution,
    refund_amount_cents: int | None,
    reason: str,
) -> Dispute:
    dispute = await _get_dispute_or_404(db, dispute_id)

    if dispute.status not in (
        DisputeStatus.HUMAN_REVIEW,
        DisputeStatus.APPEALED,
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot resolve dispute in status {dispute.status.value}.",
        )

    now = datetime.now(timezone.utc)
    target_status = (
        DisputeStatus.APPEAL_RESOLVED
        if dispute.status == DisputeStatus.APPEALED
        else DisputeStatus.RESOLVED
    )

    dispute.status = target_status
    dispute.resolution = resolution
    dispute.refund_amount_cents = refund_amount_cents
    dispute.resolved_at = now
    dispute.resolved_by = resolver_id
    await db.flush()

    try:
        producer = await get_producer()
        await producer.publish(
            "dispute-events",
            DisputeResolvedEvent(
                timestamp=now,
                dispute_id=dispute.id,
                transaction_id=dispute.transaction_id,
                resolution=resolution.value,
                refund_amount_cents=refund_amount_cents,
            ),
        )
    except Exception:
        logger.exception("Failed to publish DisputeResolvedEvent")

    await audit(
        db,
        action=AuditAction.DISPUTE_RESOLVED,
        user_id=uuid.UUID(resolver_id) if resolver_id != "ai" else None,
        resource_type="dispute",
        resource_id=dispute.id,
        detail=f"resolution={dispute.resolution}",
    )
    return dispute


async def file_appeal(
    db: AsyncSession,
    dispute_id: uuid.UUID,
    user_id: uuid.UUID,
    reason: str,
) -> Dispute:
    dispute = await _get_dispute_or_404(db, dispute_id)

    if dispute.status != DisputeStatus.RESOLVED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Can only appeal a resolved dispute.",
        )

    if dispute.filed_by_id != user_id and dispute.against_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only parties involved in the dispute may appeal.",
        )

    existing_appeal = await db.execute(
        select(Dispute).where(
            Dispute.transaction_id == dispute.transaction_id,
            Dispute.status.in_([
                DisputeStatus.APPEALED,
                DisputeStatus.APPEAL_RESOLVED,
            ]),
        )
    )
    if existing_appeal.scalar_one_or_none() is not None and dispute.status != DisputeStatus.RESOLVED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An appeal has already been filed for this transaction.",
        )

    now = datetime.now(timezone.utc)
    dispute.status = DisputeStatus.APPEALED
    dispute.appeal_reason = reason
    dispute.appeal_deadline = now + timedelta(hours=APPEAL_DEADLINE_HOURS)
    dispute.resolved_at = None
    dispute.resolution = None
    dispute.refund_amount_cents = None
    await db.flush()

    return dispute


async def get_dispute_by_id(
    db: AsyncSession,
    dispute_id: uuid.UUID,
) -> DisputeResponse:
    dispute = await _get_dispute_or_404(db, dispute_id)
    return await _to_response(db, dispute)


async def get_disputes_by_user(
    db: AsyncSession,
    user_id: uuid.UUID,
    page: int = 1,
    size: int = 20,
) -> tuple[list[DisputeResponse], int]:
    offset = (page - 1) * size

    count_q = select(func.count()).select_from(Dispute).where(
        (Dispute.filed_by_id == user_id) | (Dispute.against_id == user_id)
    )
    total = (await db.execute(count_q)).scalar() or 0

    rows_q = (
        select(Dispute)
        .where((Dispute.filed_by_id == user_id) | (Dispute.against_id == user_id))
        .order_by(Dispute.created_at.desc())
        .offset(offset)
        .limit(size)
    )
    rows = (await db.execute(rows_q)).scalars().all()

    items = [await _to_response(db, d) for d in rows]
    return items, total


async def get_disputes_queue(
    db: AsyncSession,
    status_filter: DisputeStatus | None = None,
    page: int = 1,
    size: int = 20,
) -> tuple[list[DisputeResponse], int]:
    offset = (page - 1) * size

    base = select(Dispute)
    count_base = select(func.count()).select_from(Dispute)

    if status_filter is not None:
        base = base.where(Dispute.status == status_filter)
        count_base = count_base.where(Dispute.status == status_filter)

    total = (await db.execute(count_base)).scalar() or 0

    rows_q = base.order_by(Dispute.created_at.asc()).offset(offset).limit(size)
    rows = (await db.execute(rows_q)).scalars().all()

    items = [await _to_response(db, d) for d in rows]
    return items, total


async def get_dispute_evidence(
    db: AsyncSession,
    dispute_id: uuid.UUID,
) -> list[DisputeEvidence]:
    await _get_dispute_or_404(db, dispute_id)
    result = await db.execute(
        select(DisputeEvidence)
        .where(DisputeEvidence.dispute_id == dispute_id)
        .order_by(DisputeEvidence.created_at.asc())
    )
    return list(result.scalars().all())


async def _get_dispute_or_404(
    db: AsyncSession, dispute_id: uuid.UUID
) -> Dispute:
    result = await db.execute(
        select(Dispute).where(Dispute.id == dispute_id)
    )
    dispute = result.scalar_one_or_none()
    if dispute is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dispute not found.",
        )
    return dispute


async def _get_user_name(db: AsyncSession, user_id: uuid.UUID) -> str:
    result = await db.execute(
        select(User.full_name).where(User.id == user_id)
    )
    name = result.scalar_one_or_none()
    return name or "Unknown"


async def _to_response(db: AsyncSession, dispute: Dispute) -> DisputeResponse:
    evidence_count_q = select(func.count()).select_from(DisputeEvidence).where(
        DisputeEvidence.dispute_id == dispute.id
    )
    evidence_count = (await db.execute(evidence_count_q)).scalar() or 0

    filed_by_name = await _get_user_name(db, dispute.filed_by_id)
    against_name = await _get_user_name(db, dispute.against_id)

    return DisputeResponse(
        id=dispute.id,
        transaction_id=dispute.transaction_id,
        filed_by_id=dispute.filed_by_id,
        against_id=dispute.against_id,
        reason=dispute.reason,
        description=dispute.description,
        status=dispute.status,
        resolution=dispute.resolution,
        refund_amount_cents=dispute.refund_amount_cents,
        evidence_deadline=dispute.evidence_deadline,
        resolved_at=dispute.resolved_at,
        resolved_by=dispute.resolved_by,
        appeal_reason=dispute.appeal_reason,
        appeal_deadline=dispute.appeal_deadline,
        created_at=dispute.created_at,
        updated_at=dispute.updated_at,
        evidence_count=evidence_count,
        filed_by_name=filed_by_name,
        against_name=against_name,
    )
