from uuid import UUID

from fastapi import APIRouter, Depends, Query, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession

from shared.database import get_db
from shared.schemas.common import PaginationParams
from services.user.dependencies import get_current_user
from services.user.models import User
from services.trip import service
from services.trip.schemas import (
    TripCreateRequest,
    TripListResponse,
    TripResponse,
    TripSearchParams,
    TripStatusUpdate,
)

router = APIRouter()


@router.post("/", response_model=TripResponse, status_code=201)
async def create_trip(
    payload: TripCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.create_trip(payload, current_user, db)


@router.get("/me/trips", response_model=TripListResponse)
async def get_my_trips(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.get_trips_by_traveler(current_user.id, page, size, db)


@router.get("/", response_model=TripListResponse)
async def search_trips(
    origin_city: str | None = Query(None),
    destination_city: str | None = Query(None),
    date_from: str | None = Query(None),
    date_to: str | None = Query(None),
    min_capacity: float | None = Query(None, gt=0),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    params = TripSearchParams(
        origin_city=origin_city,
        destination_city=destination_city,
        date_from=date_from,
        date_to=date_to,
        min_capacity=min_capacity,
        page=page,
        size=size,
    )
    return await service.search_trips(params, db)


@router.get("/{trip_id}", response_model=TripResponse)
async def get_trip(
    trip_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    return await service.get_trip_by_id(trip_id, db)


@router.put("/{trip_id}/status", response_model=TripResponse)
async def update_trip_status(
    trip_id: UUID,
    payload: TripStatusUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.update_trip_status(trip_id, payload.status, current_user, db)


@router.post("/{trip_id}/documents", response_model=TripResponse, status_code=201)
async def upload_document(
    trip_id: UUID,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await service.upload_trip_document(trip_id, file, current_user, db)
