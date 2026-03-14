from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from services.search.engine import SearchEngine

logger = logging.getLogger(__name__)

TRIP_INDEX = "borderbasket_trips"
REQUEST_INDEX = "borderbasket_requests"

TRIP_MAPPINGS: dict[str, Any] = {
    "properties": {
        "origin_city": {
            "type": "text",
            "fields": {"keyword": {"type": "keyword"}},
        },
        "destination_city": {
            "type": "text",
            "fields": {"keyword": {"type": "keyword"}},
        },
        "travel_date": {"type": "date"},
        "available_capacity_kg": {"type": "float"},
        "traveler_trust_score": {"type": "integer"},
        "traveler_name": {"type": "text"},
        "status": {"type": "keyword"},
    }
}

REQUEST_MAPPINGS: dict[str, Any] = {
    "properties": {
        "item_name": {"type": "text"},
        "item_description": {"type": "text"},
        "destination_address": {"type": "text"},
        "max_budget_cents": {"type": "integer"},
        "estimated_value_cents": {"type": "integer"},
        "requester_name": {"type": "text"},
        "status": {"type": "keyword"},
    }
}


async def index_trip(engine: SearchEngine, trip: Any, traveler: Any) -> bool:
    doc = {
        "origin_city": trip.origin_city,
        "destination_city": trip.destination_city,
        "travel_date": trip.travel_date.isoformat() if trip.travel_date else None,
        "available_capacity_kg": trip.available_capacity_kg,
        "traveler_trust_score": traveler.trust_score if traveler else 0,
        "traveler_name": traveler.full_name if traveler else "",
        "status": trip.status.value if hasattr(trip.status, "value") else str(trip.status),
    }
    return await engine.index_document(TRIP_INDEX, str(trip.id), doc)


async def index_request(engine: SearchEngine, request: Any, requester: Any) -> bool:
    doc = {
        "item_name": request.item_name,
        "item_description": request.item_description or "",
        "destination_address": request.destination_address,
        "max_budget_cents": request.max_budget_cents,
        "estimated_value_cents": request.estimated_value_cents,
        "requester_name": requester.full_name if requester else "",
        "status": request.status.value if hasattr(request.status, "value") else str(request.status),
    }
    return await engine.index_document(REQUEST_INDEX, str(request.id), doc)


async def remove_trip(engine: SearchEngine, trip_id: UUID) -> bool:
    return await engine.delete_document(TRIP_INDEX, str(trip_id))


async def remove_request(engine: SearchEngine, request_id: UUID) -> bool:
    return await engine.delete_document(REQUEST_INDEX, str(request_id))


async def reindex_all_trips(engine: SearchEngine, db: AsyncSession) -> int:
    from services.trip.models import Trip
    from services.user.models import User

    await engine.create_index(TRIP_INDEX, TRIP_MAPPINGS)

    result = await db.execute(select(Trip))
    trips = result.scalars().all()

    user_ids = {t.traveler_id for t in trips}
    users_result = await db.execute(select(User).where(User.id.in_(user_ids)))
    users_map = {u.id: u for u in users_result.scalars().all()}

    count = 0
    for trip in trips:
        traveler = users_map.get(trip.traveler_id)
        if await index_trip(engine, trip, traveler):
            count += 1

    logger.info("Reindexed %d/%d trips", count, len(trips))
    return count


async def reindex_all_requests(engine: SearchEngine, db: AsyncSession) -> int:
    from services.request.models import DeliveryRequest
    from services.user.models import User

    await engine.create_index(REQUEST_INDEX, REQUEST_MAPPINGS)

    result = await db.execute(select(DeliveryRequest))
    requests = result.scalars().all()

    user_ids = {r.requester_id for r in requests}
    users_result = await db.execute(select(User).where(User.id.in_(user_ids)))
    users_map = {u.id: u for u in users_result.scalars().all()}

    count = 0
    for req in requests:
        requester = users_map.get(req.requester_id)
        if await index_request(engine, req, requester):
            count += 1

    logger.info("Reindexed %d/%d requests", count, len(requests))
    return count
