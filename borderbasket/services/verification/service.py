import logging
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from services.request.models import DeliveryRequest
from services.trip.models import Trip
from services.user.models import User
from services.verification.aviation import check_flight
from services.verification.models import (
    FlightVerification,
    FlightVerificationStatus,
    ReceiptVerification,
    ReceiptVerificationStatus,
)
from services.verification.ocr import extract_flight_info, extract_receipt_info
from shared.audit import AuditAction, audit
from shared.events.kafka import get_producer
from shared.s3 import upload_file
from shared.schemas.events import FlightVerifiedEvent, ReceiptVerifiedEvent

logger = logging.getLogger(__name__)

NAME_MATCH_THRESHOLD = 0.95
PRICE_TOLERANCE_PERCENT = 20
MIN_TRAVEL_HOURS_AHEAD = 24
MAX_TRAVEL_DAYS_AHEAD = 30


def _name_similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a.upper().strip(), b.upper().strip()).ratio()


async def verify_flight_ticket(
    db: AsyncSession,
    trip_id: UUID,
    traveler_id: UUID,
    file_bytes: bytes,
    filename: str,
    content_type: str,
) -> FlightVerification:
    s3_key = await upload_file(file_bytes, filename, content_type, folder="flight-tickets")

    verification = FlightVerification(
        trip_id=trip_id,
        traveler_id=traveler_id,
        s3_key=s3_key,
        status=FlightVerificationStatus.PENDING,
    )
    db.add(verification)
    await db.flush()

    ocr_result = await extract_flight_info(file_bytes)

    verification.passenger_name_extracted = ocr_result.passenger_name
    verification.flight_number = ocr_result.flight_number
    verification.departure_city = ocr_result.departure_city
    verification.arrival_city = ocr_result.arrival_city
    verification.departure_datetime = ocr_result.departure_datetime
    verification.booking_reference_pnr = ocr_result.pnr
    verification.raw_ocr_text = (
        f"name={ocr_result.passenger_name}|flight={ocr_result.flight_number}"
        f"|dep={ocr_result.departure_city}|arr={ocr_result.arrival_city}"
        f"|dt={ocr_result.departure_datetime}|pnr={ocr_result.pnr}"
    )
    verification.status = FlightVerificationStatus.OCR_COMPLETE
    await db.flush()

    rejection_reasons: list[str] = []

    user = await db.get(User, traveler_id)
    if ocr_result.passenger_name and user:
        score = _name_similarity(ocr_result.passenger_name, user.full_name)
        verification.name_match_score = score
        if score < NAME_MATCH_THRESHOLD:
            rejection_reasons.append(
                f"Name mismatch: extracted '{ocr_result.passenger_name}' vs user '{user.full_name}' (score={score:.2f})"
            )

    trip = await db.get(Trip, trip_id)

    if ocr_result.flight_number and ocr_result.departure_datetime and trip:
        api_result = await check_flight(
            ocr_result.flight_number,
            ocr_result.departure_datetime.date(),
            origin=trip.origin_city,
            destination=trip.destination_city,
        )
        if api_result.status == "verified":
            verification.status = FlightVerificationStatus.API_VERIFIED
            if not api_result.flight_exists:
                rejection_reasons.append("Flight not found in aviation database")
            if not api_result.route_matches:
                rejection_reasons.append(
                    f"Route mismatch: ticket shows {ocr_result.departure_city}->{ocr_result.arrival_city}, "
                    f"trip expects {trip.origin_city}->{trip.destination_city}"
                )
            if not api_result.date_matches:
                rejection_reasons.append("Flight date does not match aviation records")
        elif api_result.status == "not_configured":
            logger.info("Aviation API not configured, skipping API verification for trip %s", trip_id)
        else:
            logger.warning("Aviation API error for trip %s, queuing for manual review", trip_id)
            rejection_reasons.append("Aviation API returned an error — needs manual check")

    now = datetime.now(timezone.utc)
    if ocr_result.departure_datetime:
        dep_dt = ocr_result.departure_datetime
        if dep_dt.tzinfo is None:
            dep_dt = dep_dt.replace(tzinfo=timezone.utc)
        hours_ahead = (dep_dt - now).total_seconds() / 3600
        if hours_ahead < MIN_TRAVEL_HOURS_AHEAD:
            rejection_reasons.append(
                f"Departure too soon: {hours_ahead:.1f}h ahead (min {MIN_TRAVEL_HOURS_AHEAD}h)"
            )
        if hours_ahead > MAX_TRAVEL_DAYS_AHEAD * 24:
            rejection_reasons.append(
                f"Departure too far out: {hours_ahead / 24:.0f} days ahead (max {MAX_TRAVEL_DAYS_AHEAD}d)"
            )

    if ocr_result.pnr:
        duplicate = await db.execute(
            select(FlightVerification).where(
                FlightVerification.booking_reference_pnr == ocr_result.pnr,
                FlightVerification.id != verification.id,
                FlightVerification.status.notin_([
                    FlightVerificationStatus.REJECTED,
                ]),
            )
        )
        if duplicate.scalar_one_or_none():
            rejection_reasons.append(f"Duplicate PNR: {ocr_result.pnr} already used")

    if not rejection_reasons:
        verification.status = FlightVerificationStatus.APPROVED
        verified = True
    else:
        verification.rejection_reason = "; ".join(rejection_reasons)
        hard_fail_keywords = ("mismatch", "not found", "Duplicate", "too soon", "too far")
        is_hard_fail = any(
            kw.lower() in verification.rejection_reason.lower() for kw in hard_fail_keywords
        )
        if is_hard_fail and "API returned an error" not in verification.rejection_reason:
            verification.status = FlightVerificationStatus.REJECTED
            verified = False
        else:
            verification.status = FlightVerificationStatus.MANUAL_REVIEW
            verified = False

    await db.flush()

    try:
        producer = await get_producer()
        await producer.publish(
            "verification.events",
            FlightVerifiedEvent(
                trip_id=trip_id,
                traveler_id=traveler_id,
                pnr=ocr_result.pnr or "",
                flight_number=ocr_result.flight_number or "",
                verified=verified,
                timestamp=datetime.now(timezone.utc),
            ),
        )
    except Exception:
        logger.exception("Failed to publish FlightVerifiedEvent for trip %s", trip_id)

    await audit(
        db,
        action=AuditAction.FLIGHT_VERIFIED,
        user_id=traveler_id,
        resource_type="trip",
        resource_id=trip_id,
        detail=f"status={verification.status}",
    )
    return verification


async def verify_receipt(
    db: AsyncSession,
    request_id: UUID,
    traveler_id: UUID,
    file_bytes: bytes,
    filename: str,
    content_type: str,
) -> ReceiptVerification:
    s3_key = await upload_file(file_bytes, filename, content_type, folder="receipts")

    verification = ReceiptVerification(
        request_id=request_id,
        traveler_id=traveler_id,
        s3_key=s3_key,
        status=ReceiptVerificationStatus.PENDING,
    )
    db.add(verification)
    await db.flush()

    ocr_result = await extract_receipt_info(file_bytes)

    verification.store_name = ocr_result.store_name
    verification.item_name_extracted = ocr_result.item_name
    verification.price_extracted_cents = ocr_result.price_cents
    verification.purchase_date = ocr_result.purchase_date
    verification.raw_ocr_text = (
        f"store={ocr_result.store_name}|item={ocr_result.item_name}"
        f"|price_cents={ocr_result.price_cents}|date={ocr_result.purchase_date}"
    )
    verification.status = ReceiptVerificationStatus.OCR_COMPLETE
    await db.flush()

    rejection_reasons: list[str] = []

    delivery_request = await db.get(DeliveryRequest, request_id)
    if delivery_request and ocr_result.price_cents is not None:
        agreed_cents = delivery_request.estimated_value_cents
        if agreed_cents > 0:
            deviation = abs(ocr_result.price_cents - agreed_cents) / agreed_cents * 100
            if deviation > PRICE_TOLERANCE_PERCENT:
                rejection_reasons.append(
                    f"Price deviation {deviation:.1f}%: receipt shows ${ocr_result.price_cents / 100:.2f}, "
                    f"agreed ${agreed_cents / 100:.2f} (max {PRICE_TOLERANCE_PERCENT}%)"
                )

    if not rejection_reasons:
        verification.status = ReceiptVerificationStatus.VERIFIED
        verified = True
    else:
        verification.rejection_reason = "; ".join(rejection_reasons)
        verification.status = ReceiptVerificationStatus.MANUAL_REVIEW
        verified = False

    await db.flush()

    try:
        producer = await get_producer()
        await producer.publish(
            "verification.events",
            ReceiptVerifiedEvent(
                request_id=request_id,
                traveler_id=traveler_id,
                verified=verified,
                timestamp=datetime.now(timezone.utc),
            ),
        )
    except Exception:
        logger.exception("Failed to publish ReceiptVerifiedEvent for request %s", request_id)

    await audit(
        db,
        action=AuditAction.RECEIPT_VERIFIED,
        user_id=traveler_id,
        resource_type="request",
        resource_id=request_id,
        detail=f"status={verification.status}",
    )
    return verification


async def get_verification_by_trip(
    db: AsyncSession,
    trip_id: UUID,
) -> FlightVerification | None:
    result = await db.execute(
        select(FlightVerification).where(FlightVerification.trip_id == trip_id)
    )
    return result.scalar_one_or_none()


async def get_receipt_by_request(
    db: AsyncSession,
    request_id: UUID,
) -> ReceiptVerification | None:
    result = await db.execute(
        select(ReceiptVerification).where(ReceiptVerification.request_id == request_id)
    )
    return result.scalar_one_or_none()


async def get_pending_reviews(
    db: AsyncSession,
    page: int = 1,
    size: int = 20,
) -> tuple[list[FlightVerification | ReceiptVerification], int]:
    offset = (page - 1) * size

    flight_q = select(FlightVerification).where(
        FlightVerification.status == FlightVerificationStatus.MANUAL_REVIEW
    )
    receipt_q = select(ReceiptVerification).where(
        ReceiptVerification.status == ReceiptVerificationStatus.MANUAL_REVIEW
    )

    flight_count_q = select(func.count()).select_from(
        flight_q.subquery()
    )
    receipt_count_q = select(func.count()).select_from(
        receipt_q.subquery()
    )

    flight_total = (await db.execute(flight_count_q)).scalar() or 0
    receipt_total = (await db.execute(receipt_count_q)).scalar() or 0
    total = flight_total + receipt_total

    items: list[FlightVerification | ReceiptVerification] = []

    if offset < flight_total:
        flight_results = await db.execute(
            flight_q.order_by(FlightVerification.created_at.asc())
            .offset(offset)
            .limit(size)
        )
        items.extend(flight_results.scalars().all())

    remaining = size - len(items)
    if remaining > 0:
        receipt_offset = max(0, offset - flight_total)
        receipt_results = await db.execute(
            receipt_q.order_by(ReceiptVerification.created_at.asc())
            .offset(receipt_offset)
            .limit(remaining)
        )
        items.extend(receipt_results.scalars().all())

    return items, total
