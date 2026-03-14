import logging
import math
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import and_, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from shared.audit import AuditAction, audit
from shared.events.kafka import get_producer
from shared.s3 import get_presigned_url, upload_file
from shared.schemas.events import TripCreatedEvent, TripStatusChangedEvent
from services.trip.models import (
    VALID_STATUS_TRANSITIONS,
    Trip,
    TripDocument,
    TripStatus,
)
from services.trip.schemas import (
    TripCreateRequest,
    TripListResponse,
    TripResponse,
    TripSearchParams,
)
from services.user.models import User

logger = logging.getLogger(__name__)

MAX_DOCUMENTS_PER_TRIP = 3
LOCK_HOURS_BEFORE_DEPARTURE = 6
ALLOWED_DOCUMENT_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/webp",
}
MAX_DOCUMENT_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB


async def _build_trip_response(trip: Trip, db: AsyncSession) -> TripResponse:
    traveler = await db.get(User, trip.traveler_id)
    if not traveler:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Traveler not found"
        )

    photo_url = None
    if traveler.profile_photo_key:
        photo_url = await get_presigned_url(traveler.profile_photo_key)

    await db.refresh(trip, ["documents"])
    doc_count = len(trip.documents) if trip.documents else 0

    return TripResponse(
        id=trip.id,
        traveler_id=trip.traveler_id,
        origin_city=trip.origin_city,
        destination_city=trip.destination_city,
        travel_date=trip.travel_date,
        available_capacity_kg=trip.available_capacity_kg,
        item_size_limit=trip.item_size_limit,
        status=trip.status,
        notes=trip.notes,
        is_locked=trip.is_locked,
        created_at=trip.created_at,
        updated_at=trip.updated_at,
        traveler_name=traveler.full_name,
        traveler_photo=photo_url,
        traveler_trust_score=traveler.trust_score,
        document_count=doc_count,
    )


async def create_trip(
    payload: TripCreateRequest, traveler: User, db: AsyncSession
) -> TripResponse:
    if payload.travel_date <= datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Travel date must be in the future",
        )

    trip = Trip(
        traveler_id=traveler.id,
        origin_city=payload.origin_city,
        destination_city=payload.destination_city,
        travel_date=payload.travel_date,
        available_capacity_kg=payload.available_capacity_kg,
        item_size_limit=payload.item_size_limit,
        status=TripStatus.PENDING_VERIFICATION,
        notes=payload.notes,
    )
    db.add(trip)
    await db.flush()

    producer = await get_producer()
    await producer.publish(
        "trip-events",
        TripCreatedEvent(
            trip_id=trip.id,
            traveler_id=traveler.id,
            origin_city=trip.origin_city,
            destination_city=trip.destination_city,
            travel_date=trip.travel_date,
            timestamp=datetime.now(timezone.utc),
        ),
    )

    await audit(
        db,
        action=AuditAction.TRIP_CREATED,
        user_id=traveler.id,
        resource_type="trip",
        resource_id=trip.id,
        detail=f"{payload.origin_city} → {payload.destination_city}, {payload.available_capacity_kg}kg",
    )
    return await _build_trip_response(trip, db)


async def get_trip_by_id(trip_id: UUID, db: AsyncSession) -> TripResponse:
    trip = await db.get(Trip, trip_id)
    if not trip:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Trip not found"
        )
    return await _build_trip_response(trip, db)


async def search_trips(
    params: TripSearchParams, db: AsyncSession
) -> TripListResponse:
    base_query = (
        select(Trip)
        .join(User, Trip.traveler_id == User.id)
        .where(Trip.status == TripStatus.ACTIVE)
    )

    filters = []
    if params.origin_city:
        filters.append(
            func.lower(Trip.origin_city) == params.origin_city.lower()
        )
    if params.destination_city:
        filters.append(
            func.lower(Trip.destination_city) == params.destination_city.lower()
        )
    if params.date_from:
        filters.append(Trip.travel_date >= params.date_from)
    if params.date_to:
        filters.append(Trip.travel_date <= params.date_to)
    if params.min_capacity:
        filters.append(Trip.available_capacity_kg >= params.min_capacity)

    if filters:
        base_query = base_query.where(and_(*filters))

    count_query = select(func.count()).select_from(base_query.subquery())
    result = await db.execute(count_query)
    total = result.scalar_one()

    offset = (params.page - 1) * params.size
    data_query = (
        base_query
        .order_by(User.trust_score.desc(), Trip.travel_date.asc())
        .offset(offset)
        .limit(params.size)
    )
    result = await db.execute(data_query)
    trips = result.scalars().all()

    items = [await _build_trip_response(t, db) for t in trips]

    return TripListResponse(
        items=items,
        total=total,
        page=params.page,
        size=params.size,
        pages=math.ceil(total / params.size) if total else 0,
    )


async def update_trip_status(
    trip_id: UUID,
    new_status: TripStatus,
    current_user: User,
    db: AsyncSession,
) -> TripResponse:
    trip = await db.get(Trip, trip_id)
    if not trip:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Trip not found"
        )

    if trip.traveler_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the trip owner can update status",
        )

    if trip.is_locked and new_status != TripStatus.CANCELLED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Trip is locked (within 6 hours of departure). Only cancellation is allowed.",
        )

    allowed = VALID_STATUS_TRANSITIONS.get(trip.status, set())
    if new_status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Cannot transition from {trip.status.value} to {new_status.value}",
        )

    old_status = trip.status
    trip.status = new_status
    await db.flush()

    producer = await get_producer()
    await producer.publish(
        "trip-events",
        TripStatusChangedEvent(
            trip_id=trip.id,
            old_status=old_status.value,
            new_status=new_status.value,
            timestamp=datetime.now(timezone.utc),
        ),
    )

    await audit(
        db,
        action=AuditAction.TRIP_STATUS_CHANGED,
        user_id=current_user.id,
        resource_type="trip",
        resource_id=trip.id,
        detail=f"status → {new_status.value}",
    )
    return await _build_trip_response(trip, db)


async def upload_trip_document(
    trip_id: UUID,
    file: UploadFile,
    current_user: User,
    db: AsyncSession,
) -> TripResponse:
    trip = await db.get(Trip, trip_id)
    if not trip:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Trip not found"
        )

    if trip.traveler_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the trip owner can upload documents",
        )

    doc_count = len(trip.documents) if trip.documents else 0
    if doc_count >= MAX_DOCUMENTS_PER_TRIP:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Maximum {MAX_DOCUMENTS_PER_TRIP} documents per trip",
        )

    if file.content_type not in ALLOWED_DOCUMENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type. Allowed: {', '.join(ALLOWED_DOCUMENT_TYPES)}",
        )

    data = await file.read()
    if len(data) > MAX_DOCUMENT_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File too large. Maximum size is {MAX_DOCUMENT_SIZE_BYTES // (1024 * 1024)} MB",
        )

    s3_key = await upload_file(
        data=data,
        filename=file.filename or "document",
        content_type=file.content_type or "application/octet-stream",
        folder=f"trips/{trip_id}/documents",
    )

    document = TripDocument(
        trip_id=trip_id,
        s3_key=s3_key,
        filename=file.filename or "document",
        content_type=file.content_type or "application/octet-stream",
    )
    db.add(document)
    await db.flush()
    await db.refresh(trip)

    await audit(
        db,
        action=AuditAction.TRIP_DOCUMENT_UPLOADED,
        user_id=current_user.id,
        resource_type="trip",
        resource_id=trip.id,
        detail=f"file={file.filename}",
    )
    return await _build_trip_response(trip, db)


async def get_trips_by_traveler(
    traveler_id: UUID, page: int, size: int, db: AsyncSession
) -> TripListResponse:
    base_query = select(Trip).where(Trip.traveler_id == traveler_id)

    count_result = await db.execute(
        select(func.count()).select_from(base_query.subquery())
    )
    total = count_result.scalar_one()

    offset = (page - 1) * size
    result = await db.execute(
        base_query.order_by(Trip.travel_date.desc()).offset(offset).limit(size)
    )
    trips = result.scalars().all()

    items = [await _build_trip_response(t, db) for t in trips]

    return TripListResponse(
        items=items,
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )


async def auto_lock_trips(db: AsyncSession) -> int:
    """Lock trips where departure is within LOCK_HOURS_BEFORE_DEPARTURE hours."""
    threshold = datetime.now(timezone.utc) + timedelta(hours=LOCK_HOURS_BEFORE_DEPARTURE)
    stmt = (
        update(Trip)
        .where(
            and_(
                Trip.is_locked == False,  # noqa: E712
                Trip.travel_date <= threshold,
                Trip.status.in_([TripStatus.ACTIVE, TripStatus.PENDING_VERIFICATION]),
            )
        )
        .values(is_locked=True)
        .execution_options(synchronize_session=False)
    )
    result = await db.execute(stmt)
    locked_count = result.rowcount
    if locked_count:
        logger.info("Auto-locked %d trips approaching departure", locked_count)
    return locked_count


async def mark_in_transit(db: AsyncSession) -> int:
    """Transition ACTIVE trips past their departure time to IN_TRANSIT."""
    now = datetime.now(timezone.utc)
    stmt = (
        update(Trip)
        .where(
            and_(
                Trip.status == TripStatus.ACTIVE,
                Trip.travel_date <= now,
            )
        )
        .values(status=TripStatus.IN_TRANSIT)
        .execution_options(synchronize_session=False)
    )
    result = await db.execute(stmt)
    transitioned_count = result.rowcount
    if transitioned_count:
        logger.info(
            "Transitioned %d trips to IN_TRANSIT", transitioned_count
        )
    return transitioned_count
