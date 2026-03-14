from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from shared.database import get_db
from services.user.dependencies import get_current_user
from services.user.models import User
from services.search.schemas import (
    RequestSearchQuery,
    SearchResponse,
    TripSearchQuery,
)
from services.search import service
from services.search.indexer import reindex_all_requests, reindex_all_trips

router = APIRouter()


@router.get("/trips", response_model=SearchResponse)
async def search_trips(
    query: str | None = Query(None, alias="q"),
    origin_city: str | None = Query(None),
    destination_city: str | None = Query(None),
    date_from: str | None = Query(None),
    date_to: str | None = Query(None),
    min_capacity: float | None = Query(None, gt=0),
    trust_tier: str | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
):
    params = TripSearchQuery(
        query=query,
        origin_city=origin_city,
        destination_city=destination_city,
        date_from=date_from,
        date_to=date_to,
        min_capacity=min_capacity,
        trust_tier=trust_tier,
        page=page,
        size=size,
    )
    return await service.search_trips(params)


@router.get("/requests", response_model=SearchResponse)
async def search_requests(
    query: str | None = Query(None, alias="q"),
    destination: str | None = Query(None),
    min_budget: int | None = Query(None, ge=0),
    max_budget: int | None = Query(None, ge=0),
    status: str | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
):
    params = RequestSearchQuery(
        query=query,
        destination=destination,
        min_budget=min_budget,
        max_budget=max_budget,
        status=status,
        page=page,
        size=size,
    )
    return await service.search_requests(params)


@router.post("/reindex/trips")
async def reindex_trips(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    engine = service.get_engine()
    count = await reindex_all_trips(engine, db)
    return {"status": "ok", "reindexed": count}


@router.post("/reindex/requests")
async def reindex_requests(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    engine = service.get_engine()
    count = await reindex_all_requests(engine, db)
    return {"status": "ok", "reindexed": count}


@router.get("/health")
async def search_health():
    engine = service.get_engine()
    available = await engine.is_available()
    return {
        "status": "healthy" if available else "degraded",
        "elasticsearch": "connected" if available else "unavailable",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
