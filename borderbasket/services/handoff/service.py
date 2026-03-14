import io
import logging
import math
import random
import uuid
from datetime import datetime, timedelta, timezone

import qrcode
from fastapi import HTTPException, UploadFile, status
import bcrypt as _bcrypt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.audit import AuditAction, audit
from shared.events.kafka import get_producer
from shared.s3 import upload_file
from shared.schemas.events import DisputeFiledEvent, HandoffCompletedEvent

from .models import (
    EvidenceType,
    GPSLog,
    Handoff,
    HandoffEvidence,
    HandoffStatus,
)
from .schemas import (
    GPSProximityResponse,
    GPSSubmitRequest,
    HandoffInitiateRequest,
    VerifyPINRequest,
    VerifyQRRequest,
)

logger = logging.getLogger(__name__)

QR_EXPIRY_HOURS = 2
AUTO_CONFIRM_HOURS = 26
PROXIMITY_THRESHOLD_METERS = 100.0
EARTH_RADIUS_METERS = 6_371_000.0


async def initiate_handoff(
    db: AsyncSession, payload: HandoffInitiateRequest
) -> Handoff:
    existing = await db.execute(
        select(Handoff).where(Handoff.transaction_id == payload.transaction_id)
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Handoff already exists for this transaction.",
        )

    qr_code_data = uuid.uuid4().hex
    pin_code = f"{random.randint(0, 999999):06d}"
    pin_hash = _bcrypt.hashpw(pin_code.encode(), _bcrypt.gensalt()).decode()

    now = datetime.now(timezone.utc)
    qr_expires_at = now + timedelta(hours=QR_EXPIRY_HOURS)
    auto_confirm_at = now + timedelta(hours=AUTO_CONFIRM_HOURS)

    qr_img = qrcode.make(qr_code_data)
    buf = io.BytesIO()
    qr_img.save(buf, format="PNG")
    qr_bytes = buf.getvalue()

    qr_s3_key = await upload_file(
        data=qr_bytes,
        filename="qr_code.png",
        content_type="image/png",
        folder="handoffs/qr",
    )

    handoff = Handoff(
        transaction_id=payload.transaction_id,
        requester_id=payload.requester_id,
        traveler_id=payload.traveler_id,
        qr_code_data=qr_code_data,
        qr_code_s3_key=qr_s3_key,
        pin_code=pin_code,
        pin_hash=pin_hash,
        status=HandoffStatus.QR_GENERATED,
        meeting_location=payload.meeting_location,
        qr_expires_at=qr_expires_at,
        auto_confirm_at=auto_confirm_at,
    )
    db.add(handoff)
    await db.flush()

    await audit(
        db,
        action=AuditAction.HANDOFF_INITIATED,
        user_id=payload.requester_id,
        resource_type="handoff",
        resource_id=handoff.id,
        detail=f"transaction={handoff.transaction_id}",
    )
    return handoff


async def verify_qr(
    db: AsyncSession, handoff_id: uuid.UUID, payload: VerifyQRRequest
) -> Handoff:
    handoff = await _get_handoff_or_404(db, handoff_id)

    if handoff.status not in (
        HandoffStatus.QR_GENERATED,
        HandoffStatus.PIN_SENT,
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot verify QR in status {handoff.status.value}.",
        )

    now = datetime.now(timezone.utc)
    if now > handoff.qr_expires_at:
        handoff.status = HandoffStatus.EXPIRED
        await db.flush()
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="QR code has expired.",
        )

    if handoff.qr_code_data != payload.qr_code_data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="QR code data does not match.",
        )

    handoff.status = HandoffStatus.VERIFIED
    await db.flush()
    return handoff


async def verify_pin(
    db: AsyncSession, handoff_id: uuid.UUID, payload: VerifyPINRequest
) -> Handoff:
    handoff = await _get_handoff_or_404(db, handoff_id)

    if handoff.status not in (
        HandoffStatus.QR_GENERATED,
        HandoffStatus.PIN_SENT,
        HandoffStatus.VERIFIED,
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot verify PIN in status {handoff.status.value}.",
        )

    if not _bcrypt.checkpw(payload.pin_code.encode(), handoff.pin_hash.encode()):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid PIN code.",
        )

    if handoff.status != HandoffStatus.VERIFIED:
        handoff.status = HandoffStatus.VERIFIED
    await db.flush()
    return handoff


async def submit_gps(
    db: AsyncSession,
    handoff_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: GPSSubmitRequest,
) -> GPSProximityResponse:
    handoff = await _get_handoff_or_404(db, handoff_id)

    gps_log = GPSLog(
        handoff_id=handoff.id,
        user_id=user_id,
        latitude=payload.latitude,
        longitude=payload.longitude,
        accuracy_meters=payload.accuracy_meters,
    )
    db.add(gps_log)
    await db.flush()

    requester_gps = await _get_latest_gps(db, handoff.id, handoff.requester_id)
    traveler_gps = await _get_latest_gps(db, handoff.id, handoff.traveler_id)

    if requester_gps is None or traveler_gps is None:
        return GPSProximityResponse(
            both_parties_present=False,
            distance_meters=None,
            within_range=False,
        )

    distance = _haversine(
        requester_gps.latitude,
        requester_gps.longitude,
        traveler_gps.latitude,
        traveler_gps.longitude,
    )

    return GPSProximityResponse(
        both_parties_present=True,
        distance_meters=round(distance, 2),
        within_range=distance <= PROXIMITY_THRESHOLD_METERS,
    )


async def upload_evidence_photo(
    db: AsyncSession,
    handoff_id: uuid.UUID,
    user_id: uuid.UUID,
    file: UploadFile,
) -> HandoffEvidence:
    await _get_handoff_or_404(db, handoff_id)

    contents = await file.read()
    s3_key = await upload_file(
        data=contents,
        filename=file.filename or "evidence.jpg",
        content_type=file.content_type or "image/jpeg",
        folder="handoffs/evidence",
    )

    evidence = HandoffEvidence(
        handoff_id=handoff_id,
        uploaded_by=user_id,
        evidence_type=EvidenceType.PHOTO,
        s3_key=s3_key,
    )
    db.add(evidence)
    await db.flush()
    return evidence


async def log_device_fingerprint(
    db: AsyncSession,
    handoff_id: uuid.UUID,
    user_id: uuid.UUID,
    device_info: dict,
    gps_latitude: float | None = None,
    gps_longitude: float | None = None,
) -> HandoffEvidence:
    await _get_handoff_or_404(db, handoff_id)

    evidence = HandoffEvidence(
        handoff_id=handoff_id,
        uploaded_by=user_id,
        evidence_type=EvidenceType.DEVICE_FINGERPRINT,
        device_info=device_info,
        gps_latitude=gps_latitude,
        gps_longitude=gps_longitude,
    )
    db.add(evidence)
    await db.flush()
    return evidence


async def confirm_handoff(
    db: AsyncSession, handoff_id: uuid.UUID
) -> Handoff:
    handoff = await _get_handoff_or_404(db, handoff_id)

    if handoff.status not in (HandoffStatus.VERIFIED, HandoffStatus.PIN_SENT):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot confirm handoff in status {handoff.status.value}.",
        )

    now = datetime.now(timezone.utc)
    handoff.status = HandoffStatus.CONFIRMED
    handoff.confirmed_at = now
    await db.flush()

    try:
        producer = await get_producer()
        await producer.publish(
            "handoff-events",
            HandoffCompletedEvent(
                timestamp=now,
                handoff_id=handoff.id,
                transaction_id=handoff.transaction_id,
                requester_id=handoff.requester_id,
                traveler_id=handoff.traveler_id,
            ),
        )
    except Exception:
        logger.exception("Failed to publish HandoffCompletedEvent")

    await audit(
        db,
        action=AuditAction.HANDOFF_COMPLETED,
        user_id=handoff.requester_id,
        resource_type="handoff",
        resource_id=handoff.id,
    )
    return handoff


async def auto_confirm_expired(db: AsyncSession) -> list[Handoff]:
    now = datetime.now(timezone.utc)
    result = await db.execute(
        select(Handoff).where(
            Handoff.status == HandoffStatus.VERIFIED,
            Handoff.auto_confirm_at <= now,
        )
    )
    handoffs = list(result.scalars().all())

    for handoff in handoffs:
        handoff.status = HandoffStatus.CONFIRMED
        handoff.confirmed_at = now

        await audit(
            db,
            action=AuditAction.HANDOFF_COMPLETED,
            user_id=handoff.requester_id,
            resource_type="handoff",
            resource_id=handoff.id,
        )

        try:
            producer = await get_producer()
            await producer.publish(
                "handoff-events",
                HandoffCompletedEvent(
                    timestamp=now,
                    handoff_id=handoff.id,
                    transaction_id=handoff.transaction_id,
                    requester_id=handoff.requester_id,
                    traveler_id=handoff.traveler_id,
                ),
            )
        except Exception:
            logger.exception(
                "Failed to publish HandoffCompletedEvent for auto-confirm %s",
                handoff.id,
            )

    await db.flush()
    return handoffs


async def file_dispute(
    db: AsyncSession,
    handoff_id: uuid.UUID,
    filed_by: uuid.UUID,
    reason: str,
) -> Handoff:
    handoff = await _get_handoff_or_404(db, handoff_id)

    if handoff.status == HandoffStatus.DISPUTED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Dispute already filed for this handoff.",
        )

    if handoff.status == HandoffStatus.EXPIRED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot dispute an expired handoff.",
        )

    handoff.status = HandoffStatus.DISPUTED
    await db.flush()

    try:
        producer = await get_producer()
        await producer.publish(
            "handoff-events",
            DisputeFiledEvent(
                timestamp=datetime.now(timezone.utc),
                handoff_id=handoff.id,
                transaction_id=handoff.transaction_id,
                filed_by=filed_by,
                reason=reason,
            ),
        )
    except Exception:
        logger.exception("Failed to publish DisputeFiledEvent")

    await audit(
        db,
        action=AuditAction.HANDOFF_DISPUTED,
        user_id=filed_by,
        resource_type="handoff",
        resource_id=handoff.id,
    )
    return handoff


async def get_handoff_by_id(
    db: AsyncSession, handoff_id: uuid.UUID
) -> Handoff:
    return await _get_handoff_or_404(db, handoff_id)


def _haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return the distance in meters between two GPS coordinates."""
    lat1_r, lon1_r = math.radians(lat1), math.radians(lon1)
    lat2_r, lon2_r = math.radians(lat2), math.radians(lon2)

    dlat = lat2_r - lat1_r
    dlon = lon2_r - lon1_r

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1_r) * math.cos(lat2_r) * math.sin(dlon / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return EARTH_RADIUS_METERS * c


async def _get_handoff_or_404(
    db: AsyncSession, handoff_id: uuid.UUID
) -> Handoff:
    result = await db.execute(
        select(Handoff).where(Handoff.id == handoff_id)
    )
    handoff = result.scalar_one_or_none()
    if handoff is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Handoff not found.",
        )
    return handoff


async def _get_latest_gps(
    db: AsyncSession, handoff_id: uuid.UUID, user_id: uuid.UUID
) -> GPSLog | None:
    result = await db.execute(
        select(GPSLog)
        .where(GPSLog.handoff_id == handoff_id, GPSLog.user_id == user_id)
        .order_by(GPSLog.created_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()
