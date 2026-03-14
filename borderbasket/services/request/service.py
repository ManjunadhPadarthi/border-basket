import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from services.request.models import (
    DeliveryRequest,
    Match,
    MatchStatus,
    Negotiation,
    NegotiationStatus,
    RequestPhoto,
    RequestStatus,
)
from services.request.schemas import (
    MatchResponse,
    NegotiationCreateInput,
    NegotiationRespondInput,
    NegotiationResponse,
    RequestCreateInput,
    RequestResponse,
    TripSummary,
)
from services.trip.models import Trip, TripStatus
from services.user.models import User
from shared.audit import audit, AuditAction
from shared.events.kafka import get_producer
from shared.s3 import upload_file
from shared.schemas.events import RequestMatchedEvent

NEGOTIATION_EXPIRY_HOURS = 48
MAX_PHOTOS_PER_REQUEST = 5


def _to_request_response(req: DeliveryRequest, requester_name: str) -> RequestResponse:
    return RequestResponse(
        id=req.id,
        requester_id=req.requester_id,
        requester_name=requester_name,
        item_name=req.item_name,
        item_description=req.item_description,
        estimated_value_cents=req.estimated_value_cents,
        estimated_weight_kg=req.estimated_weight_kg,
        destination_address=req.destination_address,
        max_budget_cents=req.max_budget_cents,
        status=req.status,
        matched_trip_id=req.matched_trip_id,
        matched_traveler_id=req.matched_traveler_id,
        photo_count=len(req.photos) if req.photos else 0,
        match_count=len(req.matches) if req.matches else 0,
        created_at=req.created_at,
        updated_at=req.updated_at,
    )


def _to_match_response(match: Match, trip: Trip) -> MatchResponse:
    return MatchResponse(
        id=match.id,
        request_id=match.request_id,
        trip=TripSummary(
            trip_id=trip.id,
            traveler_id=trip.traveler_id,
            origin_city=trip.origin_city,
            destination_city=trip.destination_city,
            travel_date=trip.travel_date,
            available_capacity_kg=trip.available_capacity_kg,
        ),
        score=match.score,
        delivery_fee_cents=match.delivery_fee_cents,
        status=match.status,
        created_at=match.created_at,
    )


async def create_request(
    db: AsyncSession, user: User, data: RequestCreateInput
) -> RequestResponse:
    req = DeliveryRequest(
        requester_id=user.id,
        item_name=data.item_name,
        item_description=data.item_description,
        estimated_value_cents=data.estimated_value_cents,
        estimated_weight_kg=data.estimated_weight_kg,
        destination_address=data.destination_address,
        max_budget_cents=data.max_budget_cents,
        status=RequestStatus.OPEN,
    )
    db.add(req)
    await db.flush()
    await db.refresh(req, attribute_names=["photos", "matches"])
    await audit(
        db,
        action=AuditAction.REQUEST_CREATED,
        user_id=user.id,
        resource_type="request",
        resource_id=req.id,
        detail=f"item={data.item_name}, value={data.estimated_value_cents}c",
    )
    return _to_request_response(req, user.full_name)


async def get_request_by_id(
    db: AsyncSession, request_id: uuid.UUID
) -> RequestResponse:
    stmt = (
        select(DeliveryRequest)
        .options(selectinload(DeliveryRequest.photos), selectinload(DeliveryRequest.matches))
        .where(DeliveryRequest.id == request_id)
    )
    result = await db.execute(stmt)
    req = result.scalar_one_or_none()
    if not req:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Request not found")

    user_result = await db.execute(select(User.full_name).where(User.id == req.requester_id))
    requester_name = user_result.scalar_one_or_none() or "Unknown"
    return _to_request_response(req, requester_name)


async def search_requests(
    db: AsyncSession,
    page: int,
    size: int,
    destination: str | None = None,
    status_filter: RequestStatus | None = None,
    min_budget: int | None = None,
    max_budget: int | None = None,
) -> tuple[list[RequestResponse], int]:
    conditions = []
    if destination:
        conditions.append(DeliveryRequest.destination_address.ilike(f"%{destination}%"))
    if status_filter:
        conditions.append(DeliveryRequest.status == status_filter)
    if min_budget is not None:
        conditions.append(DeliveryRequest.max_budget_cents >= min_budget)
    if max_budget is not None:
        conditions.append(DeliveryRequest.max_budget_cents <= max_budget)

    where_clause = and_(*conditions) if conditions else True

    count_stmt = select(func.count()).select_from(DeliveryRequest).where(where_clause)
    total = (await db.execute(count_stmt)).scalar_one()

    stmt = (
        select(DeliveryRequest)
        .options(selectinload(DeliveryRequest.photos), selectinload(DeliveryRequest.matches))
        .where(where_clause)
        .order_by(DeliveryRequest.created_at.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    rows = (await db.execute(stmt)).scalars().all()

    requester_ids = {r.requester_id for r in rows}
    if requester_ids:
        name_stmt = select(User.id, User.full_name).where(User.id.in_(requester_ids))
        name_rows = (await db.execute(name_stmt)).all()
        name_map = {row.id: row.full_name for row in name_rows}
    else:
        name_map = {}

    items = [
        _to_request_response(r, name_map.get(r.requester_id, "Unknown")) for r in rows
    ]
    return items, total


async def upload_request_photo(
    db: AsyncSession,
    request_id: uuid.UUID,
    user: User,
    file_data: bytes,
    filename: str,
    content_type: str,
) -> RequestResponse:
    stmt = (
        select(DeliveryRequest)
        .options(selectinload(DeliveryRequest.photos), selectinload(DeliveryRequest.matches))
        .where(DeliveryRequest.id == request_id)
    )
    result = await db.execute(stmt)
    req = result.scalar_one_or_none()
    if not req:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Request not found")
    if req.requester_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not the request owner")
    if len(req.photos) >= MAX_PHOTOS_PER_REQUEST:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Maximum {MAX_PHOTOS_PER_REQUEST} photos per request",
        )

    s3_key = await upload_file(file_data, filename, content_type, folder="request-photos")

    photo = RequestPhoto(request_id=request_id, s3_key=s3_key, filename=filename)
    db.add(photo)
    await db.flush()
    await db.refresh(req, attribute_names=["photos", "matches"])
    await audit(
        db,
        action=AuditAction.REQUEST_PHOTO_UPLOADED,
        user_id=user.id,
        resource_type="request",
        resource_id=request_id,
        detail=f"file={filename}",
    )
    return _to_request_response(req, user.full_name)


async def find_matches(
    db: AsyncSession, request_id: uuid.UUID, user: User
) -> list[MatchResponse]:
    stmt = (
        select(DeliveryRequest)
        .options(selectinload(DeliveryRequest.photos), selectinload(DeliveryRequest.matches))
        .where(DeliveryRequest.id == request_id)
    )
    result = await db.execute(stmt)
    req = result.scalar_one_or_none()
    if not req:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Request not found")
    if req.requester_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not the request owner")
    if req.status != RequestStatus.OPEN:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Request is not in OPEN status"
        )

    now = datetime.now(timezone.utc)
    trip_stmt = (
        select(Trip)
        .where(
            Trip.status == TripStatus.ACTIVE,
            Trip.destination_city.ilike(f"%{req.destination_address.split(',')[0].strip()}%"),
            Trip.travel_date >= now,
        )
    )
    if req.estimated_weight_kg:
        trip_stmt = trip_stmt.where(Trip.available_capacity_kg >= req.estimated_weight_kg)

    trips = (await db.execute(trip_stmt)).scalars().all()
    if not trips:
        return []

    traveler_ids = {t.traveler_id for t in trips}
    traveler_stmt = select(User).where(User.id.in_(traveler_ids))
    travelers = (await db.execute(traveler_stmt)).scalars().all()
    traveler_map = {t.id: t for t in travelers}

    scored_trips: list[tuple[Trip, float]] = []
    for trip in trips:
        traveler = traveler_map.get(trip.traveler_id)
        if not traveler:
            continue

        trust_norm = min(traveler.trust_score / 100.0, 1.0)

        fee_norm = 1.0 - min(req.max_budget_cents / max(req.max_budget_cents, 1), 1.0)

        days_until = (trip.travel_date.replace(tzinfo=timezone.utc) - now).days if trip.travel_date else 30
        date_norm = max(0.0, 1.0 - (days_until / 30.0))

        score = round(
            trust_norm * 0.4 + fee_norm * 0.3 + date_norm * 0.3,
            4,
        )
        scored_trips.append((trip, score))

    scored_trips.sort(key=lambda x: x[1], reverse=True)

    existing_trip_ids = {m.trip_id for m in req.matches}

    new_matches: list[Match] = []
    for trip, score in scored_trips:
        if trip.id in existing_trip_ids:
            continue
        match = Match(
            request_id=request_id,
            trip_id=trip.id,
            score=score,
            status=MatchStatus.PROPOSED,
        )
        db.add(match)
        new_matches.append(match)

    if new_matches:
        await db.flush()
        req.status = RequestStatus.MATCHED
        await db.flush()

    trip_map = {t.id: t for t in trips}
    results = [_to_match_response(m, trip_map[m.trip_id]) for m in new_matches]
    await audit(
        db,
        action=AuditAction.REQUEST_MATCHED,
        user_id=user.id,
        resource_type="request",
        resource_id=request_id,
        detail=f"found {len(results)} matches",
    )
    return results


async def get_matches(
    db: AsyncSession, request_id: uuid.UUID
) -> list[MatchResponse]:
    req_check = await db.execute(
        select(DeliveryRequest.id).where(DeliveryRequest.id == request_id)
    )
    if not req_check.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Request not found")

    stmt = (
        select(Match)
        .options(selectinload(Match.negotiations))
        .where(Match.request_id == request_id)
        .order_by(Match.score.desc())
    )
    matches = (await db.execute(stmt)).scalars().all()

    trip_ids = {m.trip_id for m in matches}
    if not trip_ids:
        return []
    trips = (await db.execute(select(Trip).where(Trip.id.in_(trip_ids)))).scalars().all()
    trip_map = {t.id: t for t in trips}

    return [_to_match_response(m, trip_map[m.trip_id]) for m in matches if m.trip_id in trip_map]


async def create_negotiation(
    db: AsyncSession, user: User, data: NegotiationCreateInput
) -> NegotiationResponse:
    stmt = (
        select(Match)
        .options(selectinload(Match.negotiations))
        .where(Match.id == data.match_id)
    )
    result = await db.execute(stmt)
    match = result.scalar_one_or_none()
    if not match:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found")
    if match.status not in (MatchStatus.PROPOSED, MatchStatus.ACCEPTED):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Match is not in a negotiable state",
        )

    pending_exists = any(n.status == NegotiationStatus.PENDING for n in match.negotiations)
    if pending_exists:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A pending negotiation already exists for this match",
        )

    negotiation = Negotiation(
        match_id=data.match_id,
        proposed_by=user.id,
        delivery_fee_cents=data.delivery_fee_cents,
        message=data.message,
        status=NegotiationStatus.PENDING,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=NEGOTIATION_EXPIRY_HOURS),
    )
    db.add(negotiation)
    await db.flush()
    await db.refresh(negotiation)
    await audit(
        db,
        action=AuditAction.NEGOTIATION_STARTED,
        user_id=user.id,
        resource_type="negotiation",
        resource_id=negotiation.id,
        detail=f"match={data.match_id}, fee={data.delivery_fee_cents}c",
    )
    return NegotiationResponse.model_validate(negotiation)


async def respond_to_negotiation(
    db: AsyncSession,
    negotiation_id: uuid.UUID,
    user: User,
    data: NegotiationRespondInput,
) -> NegotiationResponse:
    stmt = select(Negotiation).where(Negotiation.id == negotiation_id)
    result = await db.execute(stmt)
    negotiation = result.scalar_one_or_none()
    if not negotiation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Negotiation not found"
        )
    if negotiation.status != NegotiationStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Negotiation is not pending"
        )
    if datetime.now(timezone.utc) > negotiation.expires_at.replace(tzinfo=timezone.utc):
        negotiation.status = NegotiationStatus.EXPIRED
        await db.flush()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Negotiation has expired"
        )

    match_result = await db.execute(select(Match).where(Match.id == negotiation.match_id))
    match = match_result.scalar_one()

    if data.action == "accept":
        negotiation.status = NegotiationStatus.ACCEPTED
        match.status = MatchStatus.ACCEPTED
        match.delivery_fee_cents = negotiation.delivery_fee_cents

        req_result = await db.execute(
            select(DeliveryRequest).where(DeliveryRequest.id == match.request_id)
        )
        req = req_result.scalar_one()
        trip_result = await db.execute(select(Trip).where(Trip.id == match.trip_id))
        trip = trip_result.scalar_one()

        req.status = RequestStatus.ACCEPTED
        req.matched_trip_id = match.trip_id
        req.matched_traveler_id = trip.traveler_id
        await db.flush()

        producer = await get_producer()
        event = RequestMatchedEvent(
            timestamp=datetime.now(timezone.utc),
            request_id=req.id,
            trip_id=trip.id,
            requester_id=req.requester_id,
            traveler_id=trip.traveler_id,
        )
        await producer.publish("request-events", event)

    elif data.action == "reject":
        negotiation.status = NegotiationStatus.REJECTED

    elif data.action == "counter":
        if not data.counter_fee_cents:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="counter_fee_cents required for counter action",
            )
        negotiation.status = NegotiationStatus.COUNTER

        counter = Negotiation(
            match_id=negotiation.match_id,
            proposed_by=user.id,
            delivery_fee_cents=data.counter_fee_cents,
            message=data.message,
            status=NegotiationStatus.PENDING,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=NEGOTIATION_EXPIRY_HOURS),
        )
        db.add(counter)

    await db.flush()
    await db.refresh(negotiation)
    await audit(
        db,
        action=AuditAction.NEGOTIATION_RESPONDED,
        user_id=user.id,
        resource_type="negotiation",
        resource_id=negotiation_id,
        detail=f"action={data.action}",
    )
    return NegotiationResponse.model_validate(negotiation)


async def expire_negotiations(db: AsyncSession) -> int:
    now = datetime.now(timezone.utc)
    stmt = (
        select(Negotiation)
        .where(
            Negotiation.status == NegotiationStatus.PENDING,
            Negotiation.expires_at < now,
        )
    )
    expired = (await db.execute(stmt)).scalars().all()
    count = 0
    for neg in expired:
        neg.status = NegotiationStatus.EXPIRED
        count += 1
    if count:
        await db.flush()
    return count


async def get_my_requests(
    db: AsyncSession, user_id: uuid.UUID, page: int, size: int
) -> tuple[list[RequestResponse], int]:
    count_stmt = (
        select(func.count())
        .select_from(DeliveryRequest)
        .where(DeliveryRequest.requester_id == user_id)
    )
    total = (await db.execute(count_stmt)).scalar_one()

    stmt = (
        select(DeliveryRequest)
        .options(selectinload(DeliveryRequest.photos), selectinload(DeliveryRequest.matches))
        .where(DeliveryRequest.requester_id == user_id)
        .order_by(DeliveryRequest.created_at.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    rows = (await db.execute(stmt)).scalars().all()

    name_result = await db.execute(select(User.full_name).where(User.id == user_id))
    name = name_result.scalar_one_or_none() or "Unknown"

    items = [_to_request_response(r, name) for r in rows]
    return items, total
